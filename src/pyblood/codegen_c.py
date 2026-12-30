"""C11 Py_LIMITED_API (abi3) shim generator for Blood @export headers."""

from __future__ import annotations

import keyword
from dataclasses import dataclass

from pyblood.codegen_c_helpers import (
    emit_runtime_helpers,
    emit_scalar_build,
    emit_scalar_parse,
    format_class_macro,
)
from pyblood.header import (
    ExportFunction,
    HeaderModule,
    ParamSpec,
    format_abi3_hex,
    required_abi3_version,
)


@dataclass(frozen=True)
class GeneratedShim:
    """Generated C11 shim source and resolved ABI metadata."""

    source: str
    abi3_version: tuple[int, int]
    exported_names: tuple[tuple[str, str], ...]  # (c_name, py_name)


def python_name_for_export(c_name: str, symbol_prefix: str, used: set[str]) -> str:
    """Derive a collision-free Python attribute name for an exported C symbol."""
    name = c_name
    if symbol_prefix and name.startswith(symbol_prefix) and len(name) > len(symbol_prefix):
        name = name[len(symbol_prefix) :]
    if keyword.iskeyword(name) or name in used:
        name = c_name
    if keyword.iskeyword(name):
        name = f"{name}_"
    base = name
    counter = 2
    while name in used:
        name = f"{base}_{counter}"
        counter += 1
    used.add(name)
    return name


def _emit_wrapper(
    fn: ExportFunction,
    py_name: str,
    release_gil: bool,
    use_buffer: bool,
) -> list[str]:
    in_params: list[ParamSpec] = [p for p in fn.params if p.kind != "scalar_out"]
    out_params: list[ParamSpec] = [p for p in fn.params if p.kind == "scalar_out"]
    has_args = len(in_params) > 0
    wrapper_name = f"pyblood_fn_{fn.name}"

    if has_args:
        lines = [
            f"static PyObject *{wrapper_name}(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {{",
            f"    if (nargs != {len(in_params)}) {{",
            f'        PyErr_Format(PyExc_TypeError, "{py_name}() takes exactly {len(in_params)} argument(s) (%zd given)", nargs);',
            "        return NULL;",
            "    }",
        ]
    else:
        lines = [
            f"static PyObject *{wrapper_name}(PyObject *self, PyObject *Py_UNUSED(ignored)) {{",
        ]

    for idx, p in enumerate(in_params):
        if p.kind in ("slice_ro", "slice_rw") and (use_buffer or p.kind == "slice_rw"):
            lines.append(f"    Py_buffer buf_{idx} = {{0}};")
            lines.append(f"    int buf_{idx}_active = 0;")

    def cleanup_stmt(active_list: list[str]) -> str:
        return "".join(f"if ({bv}_active) {{ PyBuffer_Release(&{bv}); }} " for bv in active_list)

    active_bufs: list[str] = []
    call_args: dict[str, str] = {}

    for idx, p in enumerate(in_params):
        arg_expr = f"args[{idx}]"
        if p.kind == "scalar":
            lines.extend(
                emit_scalar_parse(p.c_type, arg_expr, f"arg_{idx}", cleanup_stmt(active_bufs))
            )
            call_args[p.name] = f"arg_{idx}"
        elif p.kind == "cstr":
            lines.extend(
                [
                    f"    const char *arg_{idx} = PyUnicode_AsUTF8AndSize({arg_expr}, NULL);",
                    f"    if (arg_{idx} == NULL) {{ {cleanup_stmt(active_bufs)}return NULL; }}",
                ]
            )
            call_args[p.name] = f"arg_{idx}"
        elif p.kind == "slice_ro" and p.elem_type in ("uint8_t", "unsigned char"):
            bv = f"buf_{idx}"
            ptr_var = f"arg_{idx}_ptr"
            len_var = f"arg_{idx}_len"
            lines.extend(
                [
                    f"    const {p.elem_type} *{ptr_var} = NULL;",
                    f"    size_t {len_var} = 0;",
                    f"    if (PyBytes_Check({arg_expr})) {{",
                    "        char *tmp_p = NULL;",
                    "        Py_ssize_t tmp_n = 0;",
                    f"        if (PyBytes_AsStringAndSize({arg_expr}, &tmp_p, &tmp_n) < 0) {{ {cleanup_stmt(active_bufs)}return NULL; }}",
                    f"        {ptr_var} = (const {p.elem_type} *)tmp_p;",
                    f"        {len_var} = (size_t)tmp_n;",
                    f"    }} else if (PyUnicode_Check({arg_expr})) {{",
                    "        Py_ssize_t tmp_n = 0;",
                    f"        const char *tmp_p = PyUnicode_AsUTF8AndSize({arg_expr}, &tmp_n);",
                    f"        if (tmp_p == NULL) {{ {cleanup_stmt(active_bufs)}return NULL; }}",
                    f"        {ptr_var} = (const {p.elem_type} *)tmp_p;",
                    f"        {len_var} = (size_t)tmp_n;",
                    f"    }} else if (PyByteArray_Check({arg_expr})) {{",
                    f"        {ptr_var} = (const {p.elem_type} *)PyByteArray_AsString({arg_expr});",
                    f"        {len_var} = (size_t)PyByteArray_Size({arg_expr});",
                ]
            )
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
                    f"        {cleanup_stmt(active_bufs[:-1] if use_buffer else active_bufs)}return NULL;",
                    "    }",
                ]
            )
            call_args[p.name] = f"{len_var} == 0 ? NULL : {ptr_var}, {len_var}"
        elif p.kind in ("slice_ro", "slice_rw"):
            bv = f"buf_{idx}"
            flags = "PyBUF_FORMAT | PyBUF_C_CONTIGUOUS"
            if p.kind == "slice_rw":
                flags += " | PyBUF_WRITABLE"
            const_kw = "const " if p.kind == "slice_ro" else ""
            fmt_cls = format_class_macro(p.elem_type)
            lines.extend(
                [
                    f"    if (PyObject_GetBuffer({arg_expr}, &{bv}, {flags}) != 0) {{ {cleanup_stmt(active_bufs)}return NULL; }}",
                    f"    {bv}_active = 1;",
                ]
            )
            active_bufs.append(bv)
            lines.extend(
                [
                    f"    if (pyblood_check_buf_format({bv}.format, {bv}.itemsize, (Py_ssize_t)sizeof({p.elem_type}), {fmt_cls}) != 0) {{ {cleanup_stmt(active_bufs)}return NULL; }}",
                    f"    size_t arg_{idx}_len = {bv}.len > 0 ? (size_t)({bv}.len / {bv}.itemsize) : 0;",
                    f"    {const_kw}{p.elem_type} *arg_{idx}_ptr = arg_{idx}_len == 0 ? NULL : ({const_kw}{p.elem_type} *){bv}.buf;",
                ]
            )
            if p.elem_type == "bool":
                lines.append(
                    f"    if (pyblood_check_bool_slice(arg_{idx}_ptr, arg_{idx}_len) != 0) {{ {cleanup_stmt(active_bufs)}return NULL; }}"
                )
            call_args[p.name] = f"arg_{idx}_ptr, arg_{idx}_len"

    for oidx, p in enumerate(out_params):
        lines.append(f"    {p.elem_type} out_{oidx} = 0;")
        call_args[p.name] = f"&out_{oidx}"

    ordered_call_args = ", ".join(call_args[p.name] for p in fn.params)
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

    lines.extend(
        [
            "    if (pyblood_raise_if_trapped(self, trap_code) != 0) {",
            "        return NULL;",
            "    }",
        ]
    )

    if is_void and not out_params:
        lines.append("    Py_RETURN_NONE;")
    elif is_void and len(out_params) == 1:
        lines.append(f"    return {emit_scalar_build(out_params[0].elem_type, 'out_0')};")
    else:
        items: list[tuple[str, str]] = []
        if not is_void:
            items.append((fn.return_type, "result"))
        for oidx, p in enumerate(out_params):
            items.append((p.elem_type, f"out_{oidx}"))
        if len(items) == 1:
            t, v = items[0]
            lines.append(f"    return {emit_scalar_build(t, v)};")
        else:
            lines.append(f"    PyObject *tup = PyTuple_New({len(items)});")
            lines.append("    if (tup == NULL) { return NULL; }")
            for pos, (t, v) in enumerate(items):
                lines.extend(
                    [
                        f"    PyObject *item_{pos} = {emit_scalar_build(t, v)};",
                        f"    if (item_{pos} == NULL) {{ Py_DECREF(tup); return NULL; }}",
                        f"    PyTuple_SetItem(tup, {pos}, item_{pos});",
                    ]
                )
            lines.append("    return tup;")
    lines.append("}")
    return lines


def generate_c_shim(
    header: HeaderModule,
    header_include: str,
    extension_stem: str,
    import_name: str | None = None,
    symbol_prefix: str = "",
    min_python: tuple[int, int] = (3, 10),
    release_gil: bool = True,
) -> GeneratedShim:
    """Generate a C11 Py_LIMITED_API shim from a parsed Blood header."""
    abi3_ver = required_abi3_version(header, min_python=min_python)
    use_buffer = abi3_ver >= (3, 11)
    exc_qualname = f"{import_name or extension_stem}.BloodTrapError"

    lines = [
        "/* Generated by PyBlood. Do not edit. */",
        "#define PY_SSIZE_T_CLEAN",
        f"#define Py_LIMITED_API {format_abi3_hex(abi3_ver)}",
        "#include <Python.h>",
        "#include <limits.h>",
        "#include <stdbool.h>",
        "#include <stddef.h>",
        "#include <stdint.h>",
        "#include <string.h>",
        f'#include "{header_include}"',
        "",
    ]
    lines.extend(emit_runtime_helpers(use_buffer, header))
    lines.append("")

    used_names: set[str] = {"BloodTrapError"}
    exported_names: list[tuple[str, str]] = []
    method_entries: list[str] = []

    for fn in header.supported_functions:
        py_name = python_name_for_export(fn.name, symbol_prefix, used_names)
        exported_names.append((fn.name, py_name))
        lines.extend(_emit_wrapper(fn, py_name, release_gil=release_gil, use_buffer=use_buffer))
        lines.append("")
        has_args = any(p.kind != "scalar_out" for p in fn.params)
        flag = "METH_FASTCALL" if has_args else "METH_NOARGS"
        method_entries.append(
            f'    {{"{py_name}", (PyCFunction)(void (*)(void))pyblood_fn_{fn.name}, {flag}, NULL}},'
        )

    method_entries.append("    {NULL, NULL, 0, NULL}")

    lines.extend(
        [
            "static PyMethodDef pyblood_methods[] = {",
            *method_entries,
            "};",
            "",
            "static int pyblood_mod_exec(PyObject *module) {",
            "    pyblood_mod_state_t *st = (pyblood_mod_state_t *)PyModule_GetState(module);",
            "    if (st == NULL) { return -1; }",
            f'    st->trap_error = PyErr_NewException("{exc_qualname}", PyExc_RuntimeError, NULL);',
            "    if (st->trap_error == NULL) { return -1; }",
            "    Py_INCREF(st->trap_error);",
            '    if (PyModule_AddObject(module, "BloodTrapError", st->trap_error) < 0) {',
            "        Py_DECREF(st->trap_error);",
            "        Py_CLEAR(st->trap_error);",
            "        return -1;",
            "    }",
        ]
    )

    for c in header.consts:
        if c.kind == "bool" and isinstance(c.value, bool):
            val_expr = f"PyBool_FromLong({1 if c.value else 0})"
        elif c.kind == "uint" and isinstance(c.value, int):
            val_expr = f"PyLong_FromUnsignedLongLong({c.value}ULL)"
        elif c.kind == "int" and isinstance(c.value, int):
            if c.value == -(1 << 63):
                val_expr = "PyLong_FromLongLong((-9223372036854775807LL - 1LL))"
            else:
                val_expr = f"PyLong_FromLongLong({c.value}LL)"
        else:
            continue
        lines.extend(
            [
                f"    {{ PyObject *cval = {val_expr};",
                "      if (cval == NULL) { return -1; }",
                f'      if (PyModule_AddObject(module, "{c.name}", cval) < 0) {{ Py_DECREF(cval); return -1; }} }}',
            ]
        )

    lines.extend(
        [
            "    return 0;",
            "}",
            "",
            "static int pyblood_mod_traverse(PyObject *module, visitproc visit, void *arg) {",
            "    pyblood_mod_state_t *st = (pyblood_mod_state_t *)PyModule_GetState(module);",
            "    if (st != NULL) { Py_VISIT(st->trap_error); }",
            "    return 0;",
            "}",
            "",
            "static int pyblood_mod_clear(PyObject *module) {",
            "    pyblood_mod_state_t *st = (pyblood_mod_state_t *)PyModule_GetState(module);",
            "    if (st != NULL) { Py_CLEAR(st->trap_error); }",
            "    return 0;",
            "}",
            "",
            "static PyModuleDef_Slot pyblood_slots[] = {",
            "    {Py_mod_exec, (void *)pyblood_mod_exec},",
            "    {0, NULL}",
            "};",
            "",
            "static struct PyModuleDef pyblood_module_def = {",
            "    PyModuleDef_HEAD_INIT,",
            f'    "{extension_stem}",',
            "    NULL,",
            "    sizeof(pyblood_mod_state_t),",
            "    pyblood_methods,",
            "    pyblood_slots,",
            "    pyblood_mod_traverse,",
            "    pyblood_mod_clear,",
            "    NULL",
            "};",
            "",
            f"PyMODINIT_FUNC PyInit_{extension_stem}(void) {{",
            "    return PyModuleDef_Init(&pyblood_module_def);",
            "}",
            "",
        ]
    )

    return GeneratedShim(
        source="\n".join(lines),
        abi3_version=abi3_ver,
        exported_names=tuple(exported_names),
    )
