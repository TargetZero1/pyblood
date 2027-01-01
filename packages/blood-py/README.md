# `blood_py` (optional Blood helper package)

`blood_py` is an opt-in helper package following Blood's own `tools/blood-swift` layout. It gives Blood extension authors a shared set of FFI error codes and documents the exact wire conventions that PyBlood lowers automatically into Python `str`/`bytes` returns, typed exceptions, and `PyType_Spec` handle classes.

> Blood `v0.0.30` does not expose user-defined proc-macro `@derive` attributes to external packages yet. Instead of patching the compiler, PyBlood reads Blood's compiler-verified `--emit-header` output directly and applies these conventions at C11 shim generation time.

## Adding `blood_py` to your project

Reference this directory in your extension's `package.blood`:

```blood
Package {
    name: "my_ext"
    version: "0.1.0"
    caps: []
    ffi: Ffi {
        symbols: ["my_ext_*"]
    }
    deps: [
        Dep { name: "blood_py", source: .Path { path: "../packages/blood-py" } }
    ]
}
```

Or pin it from Git:

```blood
Dep { name: "blood_py", source: .Git { url: "github:TargetZero1/pyblood", tag: "v0.4.0" } }
```

## Standard error codes

| Constant | Value | Default meaning |
| :--- | :---: | :--- |
| `blood_py.ERR_OK` | `0` | Success |
| `blood_py.ERR_NOT_FOUND` | `1` | Missing key or resource |
| `blood_py.ERR_INVALID_ARG` | `2` | Invalid caller input |
| `blood_py.ERR_OVERFLOW` | `3` | Arithmetic or buffer overflow |
| `blood_py.ERR_LIMIT` | `4` | Configured limit exceeded |
| `blood_py.ERR_CLOSED` | `5` | Handle already closed |
| `blood_py.ERR_INTERNAL` | `6` | Unexpected internal error |

Map those codes in `pyproject.toml`:

```toml
[tool.pyblood.errors]
base-name = "BloodError"
message-fn = "my_ext_err_msg"

[tool.pyblood.errors.codes]
"1" = "NotFoundError"
"2" = "InvalidArgError"
"3" = "OverflowError"
"4" = "LimitError"
"5" = "ClosedError"
"6" = "InternalError"
```

## Wire conventions detected by PyBlood

1. **Single-pass `str` / `bytes` sink returns:**
   - `void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx` -> returns Python `str`.
   - `void (*out_bytes)(const uint8_t *ptr, size_t len, void *ctx), void *ctx` -> returns Python `bytes`.
   - `const char *` callback pointer variants also map to Python `str`.
2. **Error channel (`fails` lowered at `@export`):**
   - `int32_t *err_code` (also `out_err`, `err_out`, `error_code`) raises `BloodError` or the configured subclass when non-zero.
3. **`std.hot` handle classes:**
   - Export `<stem>_new(...) -> u64` and `<stem>_drop(handle: u64)` plus `<stem>_<method>(handle: u64, ...)`.
   - PyBlood automatically emits a `PyType_Spec` class with `.close()`, `__enter__`/`__exit__`, `tp_dealloc`, and use-after-close `ValueError` checks.
   - Override discovery explicitly under `[tool.pyblood.classes.<Name>]` when needed.
