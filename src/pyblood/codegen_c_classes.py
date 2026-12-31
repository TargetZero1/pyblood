"""std.hot handle class discovery and PyType_Spec abi3 C11 codegen."""

from __future__ import annotations

import keyword
from collections.abc import Callable

from pyblood.config import ClassConfig
from pyblood.header import (
    ClassBindingSpec,
    ClassMethodSpec,
    ExportFunction,
    HeaderModule,
)

_HANDLE_TYPES = frozenset({"uint64_t", "uint32_t", "int64_t", "uintptr_t", "size_t"})


def _snake_to_pascal(name: str) -> str:
    parts = [p for p in name.split("_") if p]
    if not parts:
        return "Handle"
    result = "".join(p[:1].upper() + p[1:] for p in parts)
    if keyword.iskeyword(result) or not result[0].isalpha():
        return f"Cls{result}"
    return result


def _is_valid_new_fn(fn: ExportFunction, handle_type: str | None = None) -> bool:
    if not fn.supported or fn.has_sink:
        return False
    if handle_type is not None:
        return fn.return_type == handle_type
    return fn.return_type in _HANDLE_TYPES


def _is_valid_drop_fn(fn: ExportFunction, handle_type: str) -> bool:
    if not fn.supported or fn.has_sink:
        return False
    in_params = [p for p in fn.params if p.kind not in ("scalar_out", "err_out")]
    if len(in_params) != 1:
        return False
    return in_params[0].kind == "scalar" and in_params[0].c_type == handle_type


def _find_self_param_index(fn: ExportFunction, handle_type: str) -> int:
    for idx, param in enumerate(fn.params):
        if param.kind in ("scalar_out", "err_out", "sink_bytes", "sink_str"):
            continue
        if param.kind == "scalar" and param.c_type == handle_type:
            return idx
        break
    return -1


def _build_class_spec(
    name: str,
    stem_prefix: str,
    handle_type: str,
    new_fn: ExportFunction | None,
    drop_fn: ExportFunction | None,
    candidates: list[ExportFunction],
    claimed: set[str],
) -> ClassBindingSpec:
    if new_fn is not None:
        claimed.add(new_fn.name)
    if drop_fn is not None:
        claimed.add(drop_fn.name)
    methods: list[ClassMethodSpec] = []
    used_meths = {"close", "__enter__", "__exit__"}
    for fn in candidates:
        if fn.name in claimed or not fn.name.startswith(stem_prefix):
            continue
        raw_meth = fn.name[len(stem_prefix) :]
        if not raw_meth:
            continue
        py_meth = f"{raw_meth}_" if keyword.iskeyword(raw_meth) else raw_meth
        if py_meth in used_meths:
            continue
        used_meths.add(py_meth)
        self_idx = _find_self_param_index(fn, handle_type)
        methods.append(
            ClassMethodSpec(
                py_name=py_meth,
                fn=fn,
                self_param_index=self_idx,
                is_static=(self_idx < 0),
            )
        )
        claimed.add(fn.name)
    return ClassBindingSpec(
        name=name,
        handle_type=handle_type,
        new_fn=new_fn,
        drop_fn=drop_fn,
        methods=tuple(methods),
    )


def discover_classes(
    header: HeaderModule,
    symbol_prefix: str = "",
    explicit_classes: tuple[ClassConfig, ...] = (),
    auto_classes: bool = True,
    excluded_names: frozenset[str] = frozenset(),
) -> tuple[ClassBindingSpec, ...]:
    """Discover std.hot handle classes from explicit config and _new/_drop pairs."""
    supported = [fn for fn in header.supported_functions if fn.name not in excluded_names]
    by_name = {fn.name: fn for fn in supported}
    claimed: set[str] = set()
    specs: list[ClassBindingSpec] = []
    used_cls_names: set[str] = set()

    for cfg in explicit_classes:
        pfx = cfg.prefix if cfg.prefix.endswith("_") else f"{cfg.prefix}_"
        new_fn = by_name.get(f"{pfx}new")
        if new_fn is not None and not _is_valid_new_fn(new_fn, cfg.handle_type):
            new_fn = None
        drop_fn = by_name.get(f"{pfx}drop")
        if drop_fn is not None and not _is_valid_drop_fn(drop_fn, cfg.handle_type):
            drop_fn = None
        if new_fn is None and drop_fn is None:
            continue
        specs.append(
            _build_class_spec(
                name=cfg.name,
                stem_prefix=pfx,
                handle_type=cfg.handle_type,
                new_fn=new_fn,
                drop_fn=drop_fn,
                candidates=supported,
                claimed=claimed,
            )
        )
        used_cls_names.add(cfg.name)

    if auto_classes:
        for fn in supported:
            if fn.name in claimed or not fn.name.endswith("_new"):
                continue
            if not _is_valid_new_fn(fn):
                continue
            stem = fn.name[:-4]
            if not stem:
                continue
            drop_fn = by_name.get(f"{stem}_drop")
            if drop_fn is None or drop_fn.name in claimed:
                continue
            if not _is_valid_drop_fn(drop_fn, fn.return_type):
                continue
            short = (
                stem[len(symbol_prefix) :]
                if symbol_prefix
                and stem.startswith(symbol_prefix)
                and len(stem) > len(symbol_prefix)
                else stem
            )
            cls_name = _snake_to_pascal(short)
            if cls_name in used_cls_names:
                continue
            specs.append(
                _build_class_spec(
                    name=cls_name,
                    stem_prefix=f"{stem}_",
                    handle_type=fn.return_type,
                    new_fn=fn,
                    drop_fn=drop_fn,
                    candidates=supported,
                    claimed=claimed,
                )
            )
            used_cls_names.add(cls_name)

    return tuple(specs)


def class_claimed_fn_names(classes: tuple[ClassBindingSpec, ...]) -> frozenset[str]:
    """Return every C function name consumed by the bound handle classes."""
    names: set[str] = set()
    for cls in classes:
        if cls.new_fn is not None:
            names.add(cls.new_fn.name)
        if cls.drop_fn is not None:
            names.add(cls.drop_fn.name)
        for meth in cls.methods:
            names.add(meth.fn.name)
    return frozenset(names)


def emit_class_definitions(
    classes: tuple[ClassBindingSpec, ...],
    import_name: str,
    release_gil: bool,
    use_buffer: bool,
    emit_wrapper_fn: Callable[..., list[str]],
) -> list[str]:
    """Emit C11 PyType_Spec heap-type structs, lifecycle hooks, and method tables."""
    lines: list[str] = []
    for cls in classes:
        obj_ty = f"pyblood_obj_{cls.name}"
        qualname = f"{import_name}.{cls.name}"
        lines.extend(
            [
                "typedef struct {",
                "    PyObject_HEAD",
                "    PyObject *module;",
                f"    {cls.handle_type} handle;",
                "    int closed;",
                f"}} {obj_ty};",
                "",
                f"static int pyblood_drop_{cls.name}({obj_ty} *self, int raise_err) {{",
                "    if (self->closed) { return 0; }",
                "    self->closed = 1;",
            ]
        )
        if cls.drop_fn is not None:
            drop_call = f"{cls.drop_fn.name}(self->handle);"
            lines.append("    pyblood_ensure_thread_attached();")
            lines.append("    int trap_code = 0;")
            if release_gil:
                lines.append("    Py_BEGIN_ALLOW_THREADS")
            lines.append(f"    {drop_call}")
            lines.append("    if (raise_err) { trap_code = pyblood_read_trap_code(); }")
            if release_gil:
                lines.append("    Py_END_ALLOW_THREADS")
            lines.extend(
                [
                    "    if (raise_err && pyblood_raise_if_trapped(self->module, trap_code) != 0) {",
                    "        return -1;",
                    "    }",
                ]
            )
        else:
            lines.append("    (void)raise_err;")
        lines.extend(
            [
                "    return 0;",
                "}",
                "",
                f"static void pyblood_dealloc_{cls.name}(PyObject *self_obj) {{",
                "    PyTypeObject *tp = Py_TYPE(self_obj);",
                f"    {obj_ty} *self = ({obj_ty} *)self_obj;",
                f"    (void)pyblood_drop_{cls.name}(self, 0);",
                "    Py_CLEAR(self->module);",
                "    freefunc free_fn = (freefunc)PyType_GetSlot(tp, Py_tp_free);",
                "    if (free_fn != NULL) { free_fn(self_obj); }",
                "    Py_DECREF(tp);",
                "}",
                "",
                f"static PyObject *pyblood_close_{cls.name}(PyObject *self_obj, PyObject *Py_UNUSED(ignored)) {{",
                f"    {obj_ty} *self = ({obj_ty} *)self_obj;",
                f"    if (pyblood_drop_{cls.name}(self, 1) != 0) {{ return NULL; }}",
                "    Py_RETURN_NONE;",
                "}",
                "",
                f"static PyObject *pyblood_enter_{cls.name}(PyObject *self_obj, PyObject *Py_UNUSED(ignored)) {{",
                f"    {obj_ty} *self = ({obj_ty} *)self_obj;",
                "    if (self->closed) {",
                f'        PyErr_SetString(PyExc_ValueError, "{cls.name} is closed");',
                "        return NULL;",
                "    }",
                "    Py_INCREF(self_obj);",
                "    return self_obj;",
                "}",
                "",
                f"static PyObject *pyblood_exit_{cls.name}(PyObject *self_obj, PyObject *Py_UNUSED(args)) {{",
                f"    {obj_ty} *self = ({obj_ty} *)self_obj;",
                f"    if (pyblood_drop_{cls.name}(self, 1) != 0) {{ return NULL; }}",
                "    Py_RETURN_FALSE;",
                "}",
                "",
            ]
        )

        if cls.new_fn is not None:
            lines.extend(
                emit_wrapper_fn(
                    cls.new_fn,
                    cls.name,
                    release_gil=release_gil,
                    use_buffer=use_buffer,
                    wrapper_name=f"pyblood_ctor_{cls.name}",
                    ctor_class=cls,
                )
            )
            lines.append("")
            lines.extend(
                [
                    f"static PyObject *pyblood_new_{cls.name}(PyTypeObject *type, PyObject *args, PyObject *kwds) {{",
                    "    if (kwds != NULL && PyDict_Size(kwds) != 0) {",
                    f'        PyErr_SetString(PyExc_TypeError, "{cls.name}() takes no keyword arguments");',
                    "        return NULL;",
                    "    }",
                    "    PyObject *module = PyType_GetModule(type);",
                    "    if (module == NULL) { return NULL; }",
                    "    Py_ssize_t nargs = PyTuple_Size(args);",
                    "    if (nargs < 0) { return NULL; }",
                    "    PyObject *const *items = NULL;",
                    "    PyObject *stack_args[16];",
                    "    PyObject **heap_args = NULL;",
                    "    if (nargs > 0) {",
                    "        if (nargs <= 16) {",
                    "            heap_args = stack_args;",
                    "        } else {",
                    "            heap_args = (PyObject **)malloc((size_t)nargs * sizeof(PyObject *));",
                    "            if (heap_args == NULL) { PyErr_NoMemory(); return NULL; }",
                    "        }",
                    "        for (Py_ssize_t i = 0; i < nargs; i++) {",
                    "            heap_args[i] = PyTuple_GetItem(args, i);",
                    "        }",
                    "        items = (PyObject *const *)heap_args;",
                    "    }",
                    f"    PyObject *obj = pyblood_ctor_{cls.name}(module, (PyObject *)type, items, nargs);",
                    "    if (heap_args != NULL && heap_args != stack_args) { free(heap_args); }",
                    "    return obj;",
                    "}",
                    "",
                ]
            )

        meth_entries = [
            f'    {{"close", (PyCFunction)(void (*)(void))pyblood_close_{cls.name}, METH_NOARGS, NULL}},',
            f'    {{"__enter__", (PyCFunction)(void (*)(void))pyblood_enter_{cls.name}, METH_NOARGS, NULL}},',
            f'    {{"__exit__", (PyCFunction)(void (*)(void))pyblood_exit_{cls.name}, METH_VARARGS, NULL}},',
        ]
        for meth in cls.methods:
            wname = f"pyblood_m_{cls.name}_{meth.py_name}"
            if meth.is_static:
                lines.extend(
                    emit_wrapper_fn(
                        meth.fn,
                        f"{cls.name}.{meth.py_name}",
                        release_gil=release_gil,
                        use_buffer=use_buffer,
                        wrapper_name=wname,
                        static_type_owner=True,
                    )
                )
                has_args = any(
                    p.kind not in ("scalar_out", "err_out", "sink_bytes", "sink_str")
                    for p in meth.fn.params
                )
                flag = "METH_CLASS | METH_FASTCALL" if has_args else "METH_CLASS | METH_NOARGS"
            else:
                lines.extend(
                    emit_wrapper_fn(
                        meth.fn,
                        f"{cls.name}.{meth.py_name}",
                        release_gil=release_gil,
                        use_buffer=use_buffer,
                        wrapper_name=wname,
                        instance_class=cls,
                        self_param_index=meth.self_param_index,
                    )
                )
                has_args = any(
                    idx != meth.self_param_index
                    and p.kind not in ("scalar_out", "err_out", "sink_bytes", "sink_str")
                    for idx, p in enumerate(meth.fn.params)
                )
                flag = "METH_FASTCALL" if has_args else "METH_NOARGS"
            lines.append("")
            meth_entries.append(
                f'    {{"{meth.py_name}", (PyCFunction)(void (*)(void)){wname}, {flag}, NULL}},'
            )
        meth_entries.append("    {NULL, NULL, 0, NULL}")

        slots = [
            f"    {{Py_tp_dealloc, (void *)pyblood_dealloc_{cls.name}}},",
            f"    {{Py_tp_methods, (void *)pyblood_methods_{cls.name}}},",
        ]
        if cls.new_fn is not None:
            slots.insert(0, f"    {{Py_tp_new, (void *)pyblood_new_{cls.name}}},")
        slots.append("    {0, NULL}")

        lines.extend(
            [
                f"static PyMethodDef pyblood_methods_{cls.name}[] = {{",
                *meth_entries,
                "};",
                "",
                f"static PyType_Slot pyblood_slots_{cls.name}[] = {{",
                *slots,
                "};",
                "",
                f"static PyType_Spec pyblood_spec_{cls.name} = {{",
                f'    "{qualname}",',
                f"    sizeof({obj_ty}),",
                "    0,",
                "    Py_TPFLAGS_DEFAULT,",
                f"    pyblood_slots_{cls.name}",
                "};",
                "",
            ]
        )
    return lines
