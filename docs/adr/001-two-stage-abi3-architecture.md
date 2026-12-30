# ADR 001: Two-Stage C11 `abi3` Architecture

- Status: Accepted
- Date: 2026-12-30

## Context

`anomalyco/blood` (`v0.0.28`, store/cache/wire ABI unchanged from `v0.0.27`) supports C-callable libraries via `--emit cdylib`, `--emit staticlib`, `--emit-header <path.h>`, and `--rt-prefix <name>`. Calling CPython's C API directly from Blood via `extern service CPython` and `blood build --emit cdylib` runs into four hard upstream compiler and linker constraints verified in `compiler/drive_core/link_policy.blood`, `compiler/emit/cdylib_header.blood`, and `docs/guide/ffi.md`:

1. **Strict `pkg_link_ok` allowlist**: Blood refuses arbitrary non-system `-I/path/to/venv/include/python3.12`, `-L C:\Python312\libs`, and `-Wl,-undefined,dynamic_lookup` flags in package manifests.
2. **Linux `cdylib` hardcodes `-Wl,--no-undefined`**: portable `manylinux` wheels require `Py*` symbols to stay undefined and resolve from the host interpreter at load time.
3. **`--emit staticlib` target gaps**: supported on `linux-x64`, `linux-arm64`, `macos-arm64`, `ios-arm64`, and `*-linux-musl`, but not yet on `windows-x64`, `windows-arm64`, or `macos-x64`.
4. **Portable wheel requirements**:
   - Linux release links need `BLOOD_NO_RELR=1` (avoid `DT_RELR` breakage on glibc < 2.36 / `manylinux_2_28`) and `BLOOD_CPU=generic` (avoid AVX2 defaults).
   - macOS accepts `MACOSX_DEPLOYMENT_TARGET=14.4` as its lowest floor (default `15.0`); wheel tags must inspect Mach-O `LC_BUILD_VERSION`.

## Decisions

### 1. Two-Stage C11 `Py_LIMITED_API` Bridge
Instead of linking CPython directly inside `blood build`:
- **Stage 1 (Blood core)**: invoke `blood build` with `--rt-prefix <mod> --emit-header build/<mod>_blood.h` to produce `staticlib` (Linux, macOS-arm64) or `cdylib` + import library (Windows x64, macOS-x64).
- **Stage 2 (Header parse and codegen)**: parse the compiler-verified `<mod>_blood.h` (prototypes, `#define` constants, `@repr(C)` structs/enums, `_Static_assert`s, and the five `<pfx>_*` embedding-runtime hooks) to emit `build/<ext>_py.c` and `<ext>.pyi`.
- **Stage 3 (Host C link)**: link the C11 shim and Blood artifact with host `cl.exe` (linking `python3.lib`, never `python312.lib`), `clang`, or `cc`. On Windows, place `<mod>_blood.dll` next to `<ext>.pyd` and register the package directory with `os.add_dll_directory`.

This keeps PyBlood decoupled from Blood's near-daily pre-1.0 syntax and stdlib churn behind Blood's compiler-verified C ABI boundary.

### 2. Pure-Python Build Backend and CLI for v0.x
The PyBlood CLI and PEP 517/660 build backend are implemented in pure Python 3.10+ using the standard library (`tomli` only on Python 3.10).
- Zero wheel-bootstrap friction: `pip install pyblood` works identically on every OS and architecture with no prebuilt Rust/Blood CLI wheels to publish first.
- User extensions still compile to 100% native LLVM Blood code plus a thin C11 `abi3` shim.

### 3. Automatic `Py_LIMITED_API` Floor Selection (`0x030A0000` vs `0x030B0000`)
Verified directly against CPython 3.12 headers (`Include/pybuffer.h`, `Include/methodobject.h`):
- `METH_FASTCALL` and `PyUnicode_AsUTF8AndSize` are available starting at `Py_LIMITED_API 0x030A0000` (Python 3.10).
- `Py_buffer`, `PyObject_GetBuffer`, `PyBuffer_Release`, and `PyBuffer_IsContiguous` are available starting at `Py_LIMITED_API 0x030B0000` (Python 3.11).

PyBlood emits `0x030A0000` (`cp310-abi3`) when exports only use scalars, `const char *`, out-params, or read-only `[u8]` slices (`bytes`/`bytearray`/`str`), and automatically upgrades to `0x030B0000` (`cp311-abi3`) when any export requires `Py_buffer` (typed slices like `[f64]` or mutable slices `mut [T]`) or when configured via `min-python`.

### 4. Exact Trap Firewall and Multi-Extension Isolation
Every native Blood library exposes five host hooks renamed by `--rt-prefix <pfx>`:
- `<pfx>_thread_enter(void)`
- `<pfx>_thread_leave(void)`
- `<pfx>_last_trap_code(void)`
- `<pfx>_last_trap_msg(void)`
- `<pfx>_cdylib_last_trap(void)`

PyBlood enforces Blood's `rt_prefix_ok` rules, ensures every OS thread attaches once via TLS before calling Blood, and translates non-zero trap codes immediately on the same thread into `<module>.BloodTrapError` (subclass of `RuntimeError`).

### 5. Integration With `TargetZero1/bloodup`
PyBlood does not reimplement toolchain downloading or archive verification. `pyblood doctor` checks for `blood` and `bloodup` and directs users to `TargetZero1/bloodup` (and `uses: TargetZero1/bloodup@v1` in CI templates) for installing, pinning, and diagnosing Blood toolchains.

## Consequences
- Generated C11 shims remain small, auditable, and strictly `-std=c11 -Wall -Wextra -Werror` / `/W4` clean.
- Multiple PyBlood extensions imported into the same Python process never collide on `blood_*` runtime symbols.
- Windows wheels bundle one companion `<mod>_blood.dll` beside `<ext>.pyd` until Blood adds Windows `--emit staticlib`.
