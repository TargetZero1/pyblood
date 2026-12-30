# Security Policy

## Reporting a Vulnerability

Please report security issues privately through GitHub Security Advisories on
`TargetZero1/pyblood` rather than opening a public issue.

## Security Model

- Generated C11 shims validate argument counts, scalar integer bounds, and
  buffer itemsize/format before passing pointers into Blood `@export` functions.
- Empty buffers pass `NULL, 0` to Blood and `Py_buffer` views are always released
  on every exit path.
- Runtime traps thrown inside Blood are caught by Blood's `_setjmp` trap firewall
  and converted to Python `BloodTrapError` exceptions instead of aborting the
  interpreter.
- `rt-prefix` values are validated against Blood's exact identifier rules before
  being emitted into generated C code or compiler arguments.
- Release artifacts are built locally and accompanied by `SHA256SUMS.txt`.
