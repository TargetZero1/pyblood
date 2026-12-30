# PyBlood

Compile [Blood](https://github.com/anomalyco/blood) functions into native Python `abi3` wheels using a two-stage C11 `Py_LIMITED_API` bridge.

PyBlood is a pure-Python PEP 517/660 build backend, C11 shim generator, `.pyi` stub generator, and CLI. You write fast native code in Blood with `@export`, and PyBlood compiles it into a portable Python extension wheel without manual C wrappers or `setup.py`.

## How It Works

PyBlood intentionally uses a two-stage build instead of calling Python headers directly from Blood's linker:

1. **Blood core**: runs `blood build` with `--rt-prefix <mod> --emit-header build/<mod>_blood.h` (`--emit staticlib` on Linux and macOS-arm64, `--emit cdylib` on Windows x64 and macOS-x64).
2. **Header parse and codegen**: parses the compiler-verified `<mod>_blood.h` and generates:
   - `build/<ext>_py.c` (C11, `Py_LIMITED_API`, PEP 489 multi-phase init, `METH_FASTCALL`, GIL release, zero-copy `Py_buffer`, and `BloodTrapError` trap firewall).
   - `<ext>.pyi` static type stubs.
3. **Host C link**: compiles and links the shim against the Blood artifact via host `cl.exe` (linking `python3.lib` on Windows), `clang`, or `cc`.
4. **Package**: writes a deterministic `abi3` wheel (`.whl`) or source distribution (`.tar.gz`), or installs directly in editable/develop mode.

See [docs/adr/001-two-stage-abi3-architecture.md](docs/adr/001-two-stage-abi3-architecture.md) for the full design rationale and the upstream Blood compiler constraints that motivate this architecture.

## ABI Floor (`cp310-abi3` vs `cp311-abi3`)

CPython added `METH_FASTCALL` and `PyUnicode_AsUTF8AndSize` to the Limited API in Python 3.10 (`0x030A0000`), and added `Py_buffer` / `PyObject_GetBuffer` / `PyBuffer_Release` in Python 3.11 (`0x030B0000`). PyBlood automatically selects:

- `cp310-abi3` (`0x030A0000`) when exports only use scalars, `const char *`, out-params, or read-only `[u8]` (`bytes`/`bytearray`/`str`).
- `cp311-abi3` (`0x030B0000`) when exports use typed slices (`[f64]`, `[i32]`, etc.) or mutable slices (`mut [T]`).

## Quick Start

Install PyBlood (requires Python 3.10+; zero heavy dependencies):

```sh
pip install pyblood
```

Install Blood using [BloodUp](https://github.com/TargetZero1/bloodup), then check your environment:

```sh
bloodup install latest
pyblood doctor
```

Scaffold and build a new extension:

```sh
pyblood init fastmath
cd fastmath
pyblood develop --release
pyblood build --wheel --sdist
```

## CLI Commands

- `pyblood init <name> [--dir PATH] [--min-python 3.10|3.11]`: create a starter Blood + Python extension project.
- `pyblood inspect-header <header.h> [--symbol-prefix PFX] [--json]`: parse and display Blood-emitted C declarations, constants, structs, trap hooks, and required `abi3` floor.
- `pyblood doctor [--json]`: check Python headers, Windows `python3.lib`, `blood`, `bloodup`, host C compiler, and platform gotchas.
- `pyblood develop [--project DIR] [--release] [--native-cpu]`: build and place the extension + `.pyi` stub directly into the Python source tree.
- `pyblood build [--project DIR] [--out-dir dist] [--wheel] [--sdist] [--native-cpu]`: build deterministic `.whl` and/or `.tar.gz` artifacts.
- `pyblood bench [--project DIR]`: print build/import timing info for a project.

## Current Limitations (`v0.1.0`)

- Sink-callback `str`/`bytes` returns, `fails` error-channel mapping, and `std.hot` Python classes (`PyType_Spec`) are planned for `v0.3.0`.
- Free-threaded Python (`3.13t`/`3.14t` `Py_MOD_GIL_NOT_USED`) support is planned for `v0.3.0`.
- End-to-end live verification against a released `blood` binary runs in `v0.2.0` once `blood` is installed alongside `bloodup`. Current live tests compile and import real C11 `abi3` extensions against `python3.lib` using a mock Blood runtime header/library.
- Windows and macOS-x64 emit `<mod>_blood.dll`/`.dylib` alongside the extension because Blood does not yet support `--emit staticlib` on those targets.

## Development

```sh
python -m unittest discover -s tests -v
```

## License

MIT
