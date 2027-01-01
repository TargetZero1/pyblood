# Security Policy

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories on
`TargetZero1/pyblood` rather than opening a public issue.

## Security Model

- Generated C11 shims validate argument counts, scalar integer bounds, `bool`
  buffer bytes (`0` or `1` only, matching Blood's incoming `bool > 1` trap
  across all ABIs as of `87de5da`), and buffer itemsize/format before passing
  pointers into Blood `@export` functions.
- Empty buffers pass `NULL, 0` to Blood and `Py_buffer` views are always released
  on every exit path.
- Runtime traps thrown inside Blood are caught by Blood's `_setjmp` trap firewall
  and converted to Python `BloodTrapError` exceptions instead of aborting the
  interpreter. Blood `d11d000` allows `--trap abort` for native libraries (which
  drops `_setjmp` and executes `@llvm.trap()` / `SIGILL` on trap); PyBlood does
  not enable `--trap abort` by default because aborting inside a C extension
  kills the host Python interpreter.
- `rt-prefix` values are validated against Blood's exact identifier rules before
  being emitted into generated C code or compiler arguments.
- Release artifacts are built locally and accompanied by `SHA256SUMS.txt`.
