"""Function, constructor, and method C11 abi3 wrapper emitter."""

from __future__ import annotations

from pyblood.codegen_c_helpers import (
    emit_scalar_build,
    emit_scalar_parse,
    format_class_macro,
)
from pyblood.header import ClassBindingSpec, ExportFunction, ParamSpec


def _cleanup_stmt(active_list: list[str]) -> str:
    return "".join(f"if ({bv}_active) {{ PyBuffer_Release(&{bv}); }} " for bv in active_list)


def _emit_input_parse(
    p: ParamSpec,
    idx: int,
    raw_idx: int,
    use_buffer: bool,
    active_bufs: list[str],
    call_args: dict[int, str],
) -> list[str]:
    arg_expr = f"args[{idx}]"
    if p.kind == "scalar":
        call_args[raw_idx] = f"arg_{idx}"
        return emit_scalar_parse(p.c_type, arg_expr, f"arg_{idx}", _cleanup_stmt(active_bufs))
    if p.kind == "cstr":
        call_args[raw_idx] = f"arg_{idx}"
        return [
            f"    const char *arg_{idx} = PyUnicode_AsUTF8AndSize({arg_expr}, NULL);",
            f"    if (arg_{idx} == NULL) {{ {_cleanup_stmt(active_bufs)}return NULL; }}",
        ]
    if p.kind == "slice_ro" and p.elem_type in ("uint8_t", "unsigned char"):
        bv = f"buf_{idx}"
        ptr_var = f"arg_{idx}_ptr"
        len_var = f"arg_{idx}_len"
        lines = [
            f"    const {p.elem_type} *{ptr_var} = NULL;",
            f"    size_t {len_var} = 0;",
            f"    if (PyBytes_Check({arg_expr})) {{",
            "        char *tmp_p = NULL;",
            "        Py_ssize_t tmp_n = 0;",
            f"        if (PyBytes_AsStringAndSize({arg_expr}, &tmp_p, &tmp_n) < 0) {{ {_cleanup_stmt(active_bufs)}return NULL; }}",
            f"        {ptr_var} = (const {p.elem_type} *)tmp_p;",
            f"        {len_var} = (size_t)tmp_n;",
            f"    }} else if (PyUnicode_Check({arg_expr})) {{",
            "        Py_ssize_t tmp_n = 0;",
            f"        const char *tmp_p = PyUnicode_AsUTF8AndSize({arg_expr}, &tmp_n);",
            f"        if (tmp_p == NULL) {{ {_cleanup_stmt(active_bufs)}return NULL; }}",
            f"        {ptr_var} = (const {p.elem_type} *)tmp_p;",
            f"        {len_var} = (size_t)tmp_n;",
            f"    }} else if (PyByteArray_Check({arg_expr})) {{",
            f"        {ptr_var} = (const {p.elem_type} *)PyByteArray_AsString({arg_expr});",
            f"        {len_var} = (size_t)PyByteArray_Size({arg_expr});",
        ]
        if use_buffer:
            lines.extend(
                [
                    f"    }} else if (PyObject_GetBuffer({arg_expr}, &{bv}, PyBUF_SIMPLE) == 0) {{",
                    f"        {bv}_active = 1;",
                    f"        if ({bv}.len > 0) {{",
                    f"            {ptr_var} = (const {p.elem_type} *){bv}.buf;",
                    f"            {len_var} = (size_t){bv}.len;",
                    "        }",
                ]
            )
            active_bufs.append(bv)
        lines.extend(
            [
                "    } else {",
                f'        PyErr_SetString(PyExc_TypeError, "{p.name}: expected bytes, str, or bytearray");'
                if not use_buffer
                else "        /* PyObject_GetBuffer already set TypeError */",
                f"        {_cleanup_stmt(active_bufs[:-1] if use_buffer else active_bufs)}return NULL;",
                "    }",
            ]
        )
        call_args[raw_idx] = f"{len_var} == 0 ? NULL : {ptr_var}, {len_var}"
        return lines
    bv = f"buf_{idx}"
    flags = "PyBUF_FORMAT | PyBUF_C_CONTIGUOUS"
    if p.kind == "slice_rw":
        flags += " | PyBUF_WRITABLE"
    const_kw = "const " if p.kind == "slice_ro" else ""
    fmt_cls = format_class_macro(p.elem_type)
    lines = [
        f"    if (PyObject_GetBuffer({arg_expr}, &{bv}, {flags}) != 0) {{ {_cleanup_stmt(active_bufs)}return NULL; }}",
        f"    {bv}_active = 1;",
    ]
    active_bufs.append(bv)
    lines.extend(
        [
            f"    if (pyblood_check_buf_format({bv}.format, {bv}.itemsize, (Py_ssize_t)sizeof({p.elem_type}), {fmt_cls}) != 0) {{ {_cleanup_stmt(active_bufs)}return NULL; }}",
            f"    size_t arg_{idx}_len = {bv}.len > 0 ? (size_t)({bv}.len / {bv}.itemsize) : 0;",
            f"    {const_kw}{p.elem_type} *arg_{idx}_ptr = arg_{idx}_len == 0 ? NULL : ({const_kw}{p.elem_type} *){bv}.buf;",
        ]
    )
    if p.elem_type == "bool":
        lines.append(
            f"    if (pyblood_check_bool_slice(arg_{idx}_ptr, arg_{idx}_len) != 0) {{ {_cleanup_stmt(active_bufs)}return NULL; }}"
        )
    call_args[raw_idx] = f"arg_{idx}_ptr, arg_{idx}_len"
    return lines


def _emit_return_build(
    fn: ExportFunction,
    out_params: list[ParamSpec],
    sink_param: ParamSpec | None,
) -> list[str]:
    lines: list[str] = []
    is_void = fn.return_type == "void"
    sink_obj_expr: str | None = None
    if sink_param is not None:
        is_str = 1 if sink_param.kind == "sink_str" else 0
        lines.append(f"    PyObject *sink_obj = pyblood_sink_finish(&sink_buf, {is_str});")
        lines.append("    if (sink_obj == NULL) { return NULL; }")
        sink_obj_expr = "sink_obj"

    items: list[tuple[str, str]] = []
    if not is_void:
        items.append(("scalar", emit_scalar_build(fn.return_type, "result")))
    if sink_obj_expr is not None:
        items.append(("obj", sink_obj_expr))
    for i, p in enumerate(out_params):
        items.append(("scalar", emit_scalar_build(p.elem_type, f"out_{i}")))

    if not items:
        lines.append("    Py_RETURN_NONE;")
    elif len(items) == 1:
        lines.append(f"    return {items[0][1]};")
    else:
        lines.append(f"    PyObject *tup = PyTuple_New({len(items)});")
        lines.append("    if (tup == NULL) {")
        if sink_obj_expr is not None:
            lines.append("        Py_DECREF(sink_obj);")
        lines.append("        return NULL;")
        lines.append("    }")
        for pos, (kind, expr) in enumerate(items):
            if kind == "obj":
                lines.append(f"    PyTuple_SetItem(tup, {pos}, {expr});")
            else:
                lines.extend(
                    [
                        f"    PyObject *item_{pos} = {expr};",
                        f"    if (item_{pos} == NULL) {{",
                        *(["        Py_DECREF(sink_obj);"] if sink_obj_expr is not None else []),
                        "        Py_DECREF(tup);",
                        "        return NULL;",
                        "    }",
                        f"    PyTuple_SetItem(tup, {pos}, item_{pos});",
                    ]
                )
        lines.append("    return tup;")
    lines.append("}")
    return lines


def emit_wrapper(
    fn: ExportFunction,
    py_name: str,
    release_gil: bool,
    use_buffer: bool,
    wrapper_name: str | None = None,
    ctor_class: ClassBindingSpec | None = None,
    instance_class: ClassBindingSpec | None = None,
    static_type_owner: bool = False,
    self_param_index: int = -1,
) -> list[str]:
    """Emit a single C11 METH_FASTCALL/METH_NOARGS/ctor wrapper for an export."""
    in_params: list[ParamSpec] = [
        p
        for idx, p in enumerate(fn.params)
        if idx != self_param_index
        and p.kind not in ("scalar_out", "err_out", "sink_bytes", "sink_str")
    ]
    out_params: list[ParamSpec] = [p for p in fn.params if p.kind == "scalar_out"]
    sink_param = fn.sink_param
    err_out_param = fn.err_out_param
    has_args = len(in_params) > 0
    wname = wrapper_name or f"pyblood_fn_{fn.name}"

    if ctor_class is not None:
        lines = [
            f"static PyObject *{wname}(PyObject *module_obj, PyObject *type_obj, PyObject *const *args, Py_ssize_t nargs) {{",
            f"    if (nargs != {len(in_params)}) {{",
            f'        PyErr_Format(PyExc_TypeError, "{py_name}() takes exactly {len(in_params)} argument(s) (%zd given)", nargs);',
            "        return NULL;",
            "    }",
        ]
        if not has_args:
            lines.append("    (void)args;")
        mod_expr = "module_obj"
    elif has_args:
        lines = [
            f"static PyObject *{wname}(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {{",
            f"    if (nargs != {len(in_params)}) {{",
            f'        PyErr_Format(PyExc_TypeError, "{py_name}() takes exactly {len(in_params)} argument(s) (%zd given)", nargs);',
            "        return NULL;",
            "    }",
        ]
        mod_expr = "self"
    else:
        lines = [f"static PyObject *{wname}(PyObject *self, PyObject *Py_UNUSED(ignored)) {{"]
        mod_expr = "self"

    if instance_class is not None:
        obj_ty = f"pyblood_obj_{instance_class.name}"
        lines.extend(
            [
                f"    {obj_ty} *self_obj = ({obj_ty} *)self;",
                "    if (self_obj->closed) {",
                f'        PyErr_SetString(PyExc_ValueError, "{instance_class.name} is closed");',
                "        return NULL;",
                "    }",
            ]
        )
        mod_expr = "self_obj->module"
    elif static_type_owner:
        lines.extend(
            [
                "    PyObject *mod_obj = PyType_GetModule((PyTypeObject *)self);",
                "    if (mod_obj == NULL) { return NULL; }",
            ]
        )
        mod_expr = "mod_obj"

    for idx, p in enumerate(in_params):
        if p.kind in ("slice_ro", "slice_rw") and (use_buffer or p.kind == "slice_rw"):
            lines.append(f"    Py_buffer buf_{idx} = {{0}};")
            lines.append(f"    int buf_{idx}_active = 0;")

    active_bufs: list[str] = []
    call_args: dict[int, str] = {}
    in_idx = 0
    for raw_idx, p in enumerate(fn.params):
        if raw_idx == self_param_index:
            call_args[raw_idx] = "self_obj->handle"
            continue
        if p.kind in ("scalar_out", "err_out", "sink_bytes", "sink_str"):
            continue
        lines.extend(_emit_input_parse(p, in_idx, raw_idx, use_buffer, active_bufs, call_args))
        in_idx += 1

    oidx = 0
    for raw_idx, p in enumerate(fn.params):
        if p.kind == "scalar_out":
            lines.append(f"    {p.elem_type} out_{oidx} = 0;")
            call_args[raw_idx] = f"&out_{oidx}"
            oidx += 1
        elif p.kind == "err_out":
            lines.append(f"    {p.elem_type} err_out_val = 0;")
            call_args[raw_idx] = "&err_out_val"
        elif p.kind in ("sink_bytes", "sink_str"):
            cb_fn = "pyblood_sink_write_char" if p.elem_type == "char" else "pyblood_sink_write"
            lines.append("    pyblood_sink_buf_t sink_buf = {0};")
            call_args[raw_idx] = f"{cb_fn}, &sink_buf"

    ordered_call_args = ", ".join(call_args[i] for i in range(len(fn.params)))
    is_void = fn.return_type == "void"
    if not is_void:
        lines.append(f"    {fn.return_type} result = 0;")

    lines.append("    pyblood_ensure_thread_attached();")
    lines.append("    int trap_code = 0;")
    if release_gil:
        lines.append("    Py_BEGIN_ALLOW_THREADS")
    call_stmt = (
        f"{fn.name}({ordered_call_args});"
        if is_void
        else f"result = {fn.name}({ordered_call_args});"
    )
    lines.append(f"    {call_stmt}")
    lines.append("    trap_code = pyblood_read_trap_code();")
    if release_gil:
        lines.append("    Py_END_ALLOW_THREADS")

    for bv in active_bufs:
        lines.append(f"    if ({bv}_active) {{ PyBuffer_Release(&{bv}); {bv}_active = 0; }}")

    free_sink = ["        free(sink_buf.data);"] if sink_param is not None else []
    lines.extend(
        [
            f"    if (pyblood_raise_if_trapped({mod_expr}, trap_code) != 0) {{",
            *free_sink,
            "        return NULL;",
            "    }",
        ]
    )
    if err_out_param is not None:
        lines.extend(
            [
                "    if (err_out_val != 0) {",
                *free_sink,
                f"        (void)pyblood_raise_blood_error({mod_expr}, (int32_t)err_out_val);",
                "        return NULL;",
                "    }",
            ]
        )

    if ctor_class is not None:
        obj_ty = f"pyblood_obj_{ctor_class.name}"
        lines.extend(
            [
                "    allocfunc alloc_fn = (allocfunc)PyType_GetSlot((PyTypeObject *)type_obj, Py_tp_alloc);",
                f"    {obj_ty} *obj = alloc_fn != NULL ? ({obj_ty} *)alloc_fn((PyTypeObject *)type_obj, 0) : NULL;",
                "    if (obj == NULL) {",
                *(
                    [f"        {ctor_class.drop_fn.name}(result);"]
                    if ctor_class.drop_fn is not None
                    else []
                ),
                "        return NULL;",
                "    }",
                "    Py_INCREF(module_obj);",
                "    obj->module = module_obj;",
                "    obj->handle = result;",
                "    obj->closed = 0;",
                "    return (PyObject *)obj;",
                "}",
            ]
        )
        return lines

    lines.extend(_emit_return_build(fn, out_params, sink_param))
    return lines
