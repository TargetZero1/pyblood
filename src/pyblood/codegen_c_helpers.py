"""Scalar conversion and runtime helper emitters for C11 abi3 shims."""

from __future__ import annotations

from pyblood.config import ErrorMappingConfig
from pyblood.header import ExportFunction, HeaderModule

SIGNED_LIMITS: dict[str, tuple[str, str]] = {
    "int8_t": ("INT8_MIN", "INT8_MAX"),
    "signed char": ("SCHAR_MIN", "SCHAR_MAX"),
    "int16_t": ("INT16_MIN", "INT16_MAX"),
    "short": ("SHRT_MIN", "SHRT_MAX"),
    "int32_t": ("INT32_MIN", "INT32_MAX"),
    "int": ("INT_MIN", "INT_MAX"),
    "int64_t": ("INT64_MIN", "INT64_MAX"),
    "long": ("LONG_MIN", "LONG_MAX"),
    "long long": ("LLONG_MIN", "LLONG_MAX"),
    "ssize_t": ("PY_SSIZE_T_MIN", "PY_SSIZE_T_MAX"),
    "ptrdiff_t": ("PTRDIFF_MIN", "PTRDIFF_MAX"),
    "intptr_t": ("INTPTR_MIN", "INTPTR_MAX"),
}

UNSIGNED_MAX: dict[str, str] = {
    "uint8_t": "UINT8_MAX",
    "unsigned char": "UCHAR_MAX",
    "uint16_t": "UINT16_MAX",
    "unsigned short": "USHRT_MAX",
    "uint32_t": "UINT32_MAX",
    "unsigned int": "UINT_MAX",
    "uint64_t": "UINT64_MAX",
    "unsigned long": "ULONG_MAX",
    "unsigned long long": "ULLONG_MAX",
    "size_t": "SIZE_MAX",
    "uintptr_t": "UINTPTR_MAX",
}

_FMT_CLASS: dict[str, str] = {
    "float": "PYBLOOD_FMT_FLOAT",
    "double": "PYBLOOD_FMT_FLOAT",
    "bool": "PYBLOOD_FMT_BOOL",
    "char": "PYBLOOD_FMT_INT",
}


def format_class_macro(elem_type: str) -> str:
    """Return the C enum constant matching a slice element type's buffer format class."""
    if elem_type in _FMT_CLASS:
        return _FMT_CLASS[elem_type]
    if elem_type in UNSIGNED_MAX:
        return "PYBLOOD_FMT_UINT"
    return "PYBLOOD_FMT_INT"


def emit_scalar_parse(c_type: str, py_expr: str, target_var: str, cleanup: str) -> list[str]:
    """Emit C11 code parsing a Python object into a range-checked C scalar."""
    if c_type == "bool":
        return [
            f"    int {target_var}_tmp = PyObject_IsTrue({py_expr});",
            f"    if ({target_var}_tmp < 0) {{ {cleanup}return NULL; }}",
            f"    bool {target_var} = ({target_var}_tmp != 0);",
        ]
    if c_type in ("float", "double"):
        return [
            f"    double {target_var}_tmp = PyFloat_AsDouble({py_expr});",
            f"    if ({target_var}_tmp == -1.0 && PyErr_Occurred()) {{ {cleanup}return NULL; }}",
            f"    {c_type} {target_var} = ({c_type}){target_var}_tmp;",
        ]
    if c_type in UNSIGNED_MAX:
        max_macro = UNSIGNED_MAX[c_type]
        lines = [
            f"    unsigned long long {target_var}_tmp = PyLong_AsUnsignedLongLong({py_expr});",
            f"    if ({target_var}_tmp == (unsigned long long)-1 && PyErr_Occurred()) {{ {cleanup}return NULL; }}",
        ]
        if max_macro != "ULLONG_MAX":
            lines.append(
                f"    if ({target_var}_tmp > (unsigned long long){max_macro}) {{"
                f' PyErr_SetString(PyExc_OverflowError, "{c_type} out of range");'
                f" {cleanup}return NULL; }}"
            )
        lines.append(f"    {c_type} {target_var} = ({c_type}){target_var}_tmp;")
        return lines
    if c_type in SIGNED_LIMITS or c_type == "char":
        min_macro, max_macro = SIGNED_LIMITS.get(c_type, ("CHAR_MIN", "CHAR_MAX"))
        lines = [
            f"    long long {target_var}_tmp = PyLong_AsLongLong({py_expr});",
            f"    if ({target_var}_tmp == -1 && PyErr_Occurred()) {{ {cleanup}return NULL; }}",
        ]
        if min_macro != "LLONG_MIN" or max_macro != "LLONG_MAX":
            lines.append(
                f"    if ({target_var}_tmp < (long long){min_macro} || {target_var}_tmp > (long long){max_macro}) {{"
                f' PyErr_SetString(PyExc_OverflowError, "{c_type} out of range");'
                f" {cleanup}return NULL; }}"
            )
        lines.append(f"    {c_type} {target_var} = ({c_type}){target_var}_tmp;")
        return lines
    raise ValueError(f"unsupported scalar C type: {c_type}")


def emit_scalar_build(c_type: str, expr: str) -> str:
    """Return a C expression converting a C scalar to a new PyObject*."""
    if c_type == "bool":
        return f"PyBool_FromLong((long)({expr} ? 1 : 0))"
    if c_type in ("float", "double"):
        return f"PyFloat_FromDouble((double)({expr}))"
    if c_type in UNSIGNED_MAX:
        return f"PyLong_FromUnsignedLongLong((unsigned long long)({expr}))"
    return f"PyLong_FromLongLong((long long)({expr}))"


def emit_runtime_helpers(
    use_buffer: bool,
    header: HeaderModule,
    use_sink: bool = False,
    use_errors: bool = False,
    errors: ErrorMappingConfig | None = None,
    message_fn: ExportFunction | None = None,
    class_names: tuple[str, ...] = (),
) -> list[str]:
    """Emit TLS thread attach, trap firewall, optional sink, error, and Py_buffer helpers."""
    enter_hook = header.hook_name("thread_enter")
    code_hook = header.hook_name("last_trap_code")
    msg_hook = header.hook_name("last_trap_msg")
    err_cfg = errors or ErrorMappingConfig()

    state_fields = ["    PyObject *trap_error;"]
    if use_errors:
        state_fields.append("    PyObject *error_base;")
        for idx, _ in enumerate(err_cfg.codes):
            state_fields.append(f"    PyObject *err_cls_{idx};")
    for cls_name in class_names:
        state_fields.append(f"    PyObject *cls_{cls_name};")

    lines = [
        "#if defined(_MSC_VER)",
        "#define PYBLOOD_TLS __declspec(thread)",
        "#else",
        "#define PYBLOOD_TLS _Thread_local",
        "#endif",
        "",
        "typedef struct {",
        *state_fields,
        "} pyblood_mod_state_t;",
        "",
        "static PYBLOOD_TLS int pyblood_tls_attached = 0;",
        "",
        "static void pyblood_ensure_thread_attached(void) {",
        "    if (!pyblood_tls_attached) {",
    ]
    if enter_hook is not None:
        lines.append(f"        (void){enter_hook}();")
    lines.extend(
        [
            "        pyblood_tls_attached = 1;",
            "    }",
            "}",
            "",
            "static int pyblood_raise_if_trapped(PyObject *module, int trap_code) {",
            "    if (trap_code == 0) {",
            "        return 0;",
            "    }",
            "    pyblood_mod_state_t *st = (pyblood_mod_state_t *)PyModule_GetState(module);",
            "    PyObject *exc = (st != NULL && st->trap_error != NULL) ? st->trap_error : PyExc_RuntimeError;",
        ]
    )
    if msg_hook is not None:
        lines.extend(
            [
                f"    const char *msg = {msg_hook}();",
                "    if (msg == NULL || msg[0] == '\\0') { msg = \"runtime trap\"; }",
                '    PyErr_Format(exc, "[blood trap %d] %s", trap_code, msg);',
            ]
        )
    else:
        lines.append('    PyErr_Format(exc, "[blood trap %d]", trap_code);')
    lines.extend(["    return -1;", "}"])

    if code_hook is not None:
        lines.extend(
            [
                "",
                "static int pyblood_read_trap_code(void) {",
                f"    return (int){code_hook}();",
                "}",
            ]
        )
    else:
        lines.extend(["", "static int pyblood_read_trap_code(void) { return 0; }"])

    if use_sink:
        lines.extend(
            [
                "",
                "typedef struct {",
                "    uint8_t *data;",
                "    size_t len;",
                "    size_t cap;",
                "    int oom;",
                "} pyblood_sink_buf_t;",
                "",
                "static void pyblood_sink_write(const uint8_t *ptr, size_t len, void *ctx) {",
                "    pyblood_sink_buf_t *buf = (pyblood_sink_buf_t *)ctx;",
                "    if (buf == NULL || buf->oom || len == 0 || ptr == NULL) {",
                "        return;",
                "    }",
                "    if (len > SIZE_MAX - buf->len) {",
                "        buf->oom = 1;",
                "        return;",
                "    }",
                "    size_t need = buf->len + len;",
                "    if (need > buf->cap) {",
                "        size_t new_cap = buf->cap > 0 ? buf->cap : 64;",
                "        while (new_cap < need) {",
                "            if (new_cap > SIZE_MAX / 2) { new_cap = need; break; }",
                "            new_cap *= 2;",
                "        }",
                "        uint8_t *next = (uint8_t *)realloc(buf->data, new_cap);",
                "        if (next == NULL) {",
                "            buf->oom = 1;",
                "            return;",
                "        }",
                "        buf->data = next;",
                "        buf->cap = new_cap;",
                "    }",
                "    memcpy(buf->data + buf->len, ptr, len);",
                "    buf->len = need;",
                "}",
                "",
                "static void pyblood_sink_write_char(const char *ptr, size_t len, void *ctx) {",
                "    pyblood_sink_write((const uint8_t *)ptr, len, ctx);",
                "}",
                "",
                "static PyObject *pyblood_sink_finish(pyblood_sink_buf_t *buf, int is_str) {",
                "    PyObject *out = NULL;",
                "    if (buf->oom) {",
                "        PyErr_NoMemory();",
                "    } else if (buf->len > (size_t)PY_SSIZE_T_MAX) {",
                '        PyErr_SetString(PyExc_OverflowError, "sink output exceeds PY_SSIZE_T_MAX");',
                "    } else {",
                '        const char *src = buf->data != NULL ? (const char *)buf->data : "";',
                "        out = is_str ? PyUnicode_FromStringAndSize(src, (Py_ssize_t)buf->len)",
                "                     : PyBytes_FromStringAndSize(src, (Py_ssize_t)buf->len);",
                "    }",
                "    free(buf->data);",
                "    buf->data = NULL;",
                "    buf->len = 0;",
                "    buf->cap = 0;",
                "    return out;",
                "}",
            ]
        )

    if use_errors:
        lines.extend(
            [
                "",
                "static int pyblood_raise_blood_error(PyObject *module, int32_t code) {",
                "    pyblood_mod_state_t *st = (pyblood_mod_state_t *)PyModule_GetState(module);",
                "    PyObject *exc = (st != NULL && st->error_base != NULL) ? st->error_base : PyExc_RuntimeError;",
                "    if (st != NULL) {",
                "        switch (code) {",
            ]
        )
        for idx, (code_val, _) in enumerate(err_cfg.codes):
            lines.append(
                f"        case {code_val}: if (st->err_cls_{idx} != NULL) {{ exc = st->err_cls_{idx}; }} break;"
            )
        lines.extend(
            [
                "        default: break;",
                "        }",
                "    }",
            ]
        )
        if message_fn is not None:
            if len(message_fn.raw_params) == 0:
                lines.append(f"    const char *msg = {message_fn.name}();")
            else:
                lines.append(
                    f"    const char *msg = {message_fn.name}(({message_fn.raw_params[0].c_type})code);"
                )
            lines.extend(
                [
                    "    if (msg != NULL && msg[0] != '\\0') {",
                    '        PyErr_Format(exc, "%s (code %d)", msg, (int)code);',
                    "    } else {",
                    '        PyErr_Format(exc, "[blood error %d]", (int)code);',
                    "    }",
                ]
            )
        else:
            lines.append('    PyErr_Format(exc, "[blood error %d]", (int)code);')
        lines.extend(["    return -1;", "}"])

    if use_buffer:
        lines.extend(
            [
                "",
                "enum { PYBLOOD_FMT_INT = 1, PYBLOOD_FMT_UINT = 2, PYBLOOD_FMT_FLOAT = 3, PYBLOOD_FMT_BOOL = 4 };",
                "",
                "static int pyblood_check_buf_format(const char *fmt, Py_ssize_t itemsize, Py_ssize_t expected, int want_cls) {",
                "    if (itemsize != expected) {",
                '        PyErr_Format(PyExc_TypeError, "buffer itemsize mismatch: expected %zd, got %zd", expected, itemsize);',
                "        return -1;",
                "    }",
                "    if (fmt == NULL || fmt[0] == '\\0') {",
                "        return 0;",
                "    }",
                "    const char *p = fmt;",
                "    if (*p == '@' || *p == '=' || *p == '<' || *p == '>' || *p == '!') { p++; }",
                "    char ch = *p;",
                "    int ok = 0;",
                "    if (want_cls == PYBLOOD_FMT_FLOAT) {",
                "        ok = (ch == 'f' || ch == 'd');",
                "    } else if (want_cls == PYBLOOD_FMT_BOOL) {",
                "        ok = (ch == '?');",
                "    } else if (want_cls == PYBLOOD_FMT_UINT) {",
                "        ok = (ch == 'B' || ch == 'H' || ch == 'I' || ch == 'L' || ch == 'Q');",
                "    } else {",
                "        ok = (ch == 'b' || ch == 'h' || ch == 'i' || ch == 'l' || ch == 'q' || ch == 'c' || ch == 'n');",
                "    }",
                "    if (!ok) {",
                '        PyErr_Format(PyExc_TypeError, "buffer format %s does not match expected C type", fmt);',
                "        return -1;",
                "    }",
                "    return 0;",
                "}",
                "",
                "static int pyblood_check_bool_slice(const bool *ptr, size_t len) {",
                "    const unsigned char *bytes = (const unsigned char *)ptr;",
                "    for (size_t i = 0; i < len; i++) {",
                "        if (bytes[i] > 1) {",
                '            PyErr_SetString(PyExc_ValueError, "bool buffer element must be 0 or 1");',
                "            return -1;",
                "        }",
                "    }",
                "    return 0;",
                "}",
            ]
        )
    return lines
