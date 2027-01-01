# Changelog

All notable changes to PyBlood will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2027-01-01

### Added
- `pyblood --version` flag reporting `pyblood 1.0.0`.
- `docs/PYPI.md` publish checklist and `1.x` compatibility contract covering pre-flight checks, `twine check`, TestPyPI dry run, PyPI upload, Trusted Publishing (OIDC) notes, post-publish smoke checks, and yank/rollback policy.
- `tests/test_v100_release.py` verifying `--version`, full self-built wheel metadata (`METADATA`, `WHEEL`, `RECORD` SHA-256 digests, `LICENSE`, `entry_points.txt`), clean isolated import, and `docs/PYPI.md` hygiene.

### Changed
- Documented upstream Blood `v0.0.30` post-release security/ABI commits in `SECURITY.md` and `README.md`: `d11d000` (`--trap abort` for native libraries; PyBlood intentionally stays on the unwinding `_setjmp` firewall by default), `87de5da` (incoming `bool > 1` traps across all ABIs), `d1eb8ed` (`abi.c` header refactor), and `590cf63` (ELF base libs after package libs).
- Upgraded `pyproject.toml` classifier to `Development Status :: 4 - Beta` and bumped package and wheel generator metadata to `1.0.0`.

## [0.4.0] - 2027-01-01

### Added
- Optional Blood helper package under `packages/blood-py/` (mirroring upstream `tools/blood-swift` layout) with `ERR_*` constants, `is_ok`, `err_code_name`, and documented wire conventions for sinks, error channels, and `std.hot` handle classes.
- Reproducible benchmark suite `docs/bench.py` (`--runs`, `--quick`, `--json`) and measured Windows 11 x64 baseline `docs/bench_results.json` comparing Pure Python, stdlib (`math.sumprod`, `bytes.count`), NumPy, and PyBlood's real C11 `abi3` shim (`dot` 76.8x, `scale_inplace` 511.0x, `count_byte` 43.4x vs pure Python).
- `cibuildwheel` + `TargetZero1/bloodup@v1` consumer workflow generator (`src/pyblood/ci_template.py`), reference copy at `templates/cibuildwheel-bloodup.yml`, `pyblood ci-template` CLI command, and `pyblood init --with-ci`.
- Blood `v0.0.30` non-Windows AArch64 Clang 18+ / Apple Clang 17+ floor check in `pyblood doctor` (`parse_clang_version` and `check_aarch64_clang_floor`).
- Launch kit drafts in `docs/LAUNCH.md` (Show HN, `r/Python` showcase thread, zero-link `r/SideProject`, and blog walkthrough outline).
- `tests/test_v040_features.py` covering Clang floor checks, `init --with-ci`, `ci-template`, `packages/blood-py`, and `docs/bench.py --quick`.

### Changed
- Bumped package and wheel generator metadata to `0.4.0`.

## [0.3.0] - 2027-01-01

### Added
- Sink-callback single-pass `str` and `bytes` return lowering (`void (*cb)(const uint8_t *, size_t, void *)` and `const char *` variants, named or unnamed callback parameters) using pure-C GIL-free `realloc`/`memcpy` accumulation and `PyUnicode_FromStringAndSize` / `PyBytes_FromStringAndSize`.
- `fails` / `err_out` error-channel mapping via `[tool.pyblood.errors]` (`base-name`, `message-fn`, and `codes`) creating typed Python exception subclasses of `BloodError` (or custom base) and hiding `message-fn` from top-level module exports.
- `std.hot` handle class codegen (`PyType_Spec` + `PyType_Slot` + `tp_dealloc`) with automatic discovery of `<stem>_new` / `<stem>_drop` pairs plus explicit `[tool.pyblood.classes.<Name>]` overrides, context manager (`__enter__`/`__exit__`), idempotent `.close()`, use-after-close `ValueError`, and `@classmethod` static helpers.
- Opt-in free-threaded Python (`3.13t`/`3.14t`) support via `free-threaded = true` (guarding `#define Py_LIMITED_API` with `#ifndef Py_GIL_DISABLED`, emitting `Py_MOD_GIL_NOT_USED` slot, and supporting `cp31Xt-cp31Xt` wheel tags / `EXT_SUFFIX`).
- Blood `v0.0.29` header compatibility (`8a58727` / `#13289`): skips function-like `#define` macros and `BLOOD_ALIGNAS`/`BLOOD_ALIGN` guards, and strips `BLOOD_ALIGN(N)`/`BLOOD_ALIGNAS(N)`/`_Alignas(N)` in struct headers and fields.
- `tests/test_v030_features.py` covering `BLOOD_ALIGNAS`, free-threaded codegen/tags, sink edge cases, TOML error/class parsing, `.pyi` `ast.parse()`, and a live native MSVC `/W4` DLL + `.pyd` E2E test exercising `str`/`bytes` sinks, `NotFoundError`/`InvalidInputError`, and `Counter` handle lifecycle.

### Changed
- Modularized header parameter lowering into `header_params.py`, handle class codegen into `codegen_c_classes.py`, and C11 wrapper emission into `codegen_c_wrapper.py` (all source modules under 500 lines).
- Updated `.pyi` stub generator to emit `BloodError` subclasses, `str`/`bytes` sink returns, and bound handle classes with `@classmethod` helpers.
- `format_wheel_file` generator default bumped to `pyblood 0.3.0`.

## [0.2.0] - 2026-12-30

### Added
- `pyblood audit <wheel.whl> [--json]` verifying PEP 427 `RECORD` SHA-256 hashes, Windows sibling `*_blood.dll` placement and `os.add_dll_directory` loader presence, stray build artifacts (`.pdb`, `.exp`, `.implib`, `.obj`, `.o`), and privacy path leaks.
- `build_blood_command()` exposing explicit `BLOOD_NO_RELR=1`, `BLOOD_CPU=generic`, `--no-relr`, `--blood-cpu`, `tool.pyblood.blood-cpu`, and `MACOSX_DEPLOYMENT_TARGET=14.4` controls across Linux, macOS, and Windows.
- BloodUp native toolchain path fallback in `find_blood_executable()` (`%LOCALAPPDATA%\Blood\bin\blood.exe` on Windows, `~/.blood/bin/blood` on POSIX).
- Fat/universal Mach-O header support (`0xCAFEBABE` / `0xBEBAFECA`) in `read_macho_minos()`, selecting the highest deployment target across slices with the `14.4` floor.
- Incremental `pyblood develop` fingerprint caching (`build/pyblood/.build-state.json`) skipping unchanged rebuilds, plus `--force` to override.
- Automatic `pyblood_check_bool_slice()` entry check for `[bool]` and `mut [bool]` buffers raising `ValueError` on bytes `> 1` to match upstream Blood `a524c11` (`#12716`).
- End-to-end pipeline test (`tests/test_v020_features.py`) driving a fake `blood` CLI that compiles a real native DLL + import library, runs `build_wheel`, runs `audit_wheel`, imports the wrapper package with `os.add_dll_directory`, calls exports + `BloodTrapError` + `mut [bool]` rejection, and verifies incremental `develop` cache hits.

### Changed
- `build_wheel()` runs `audit_wheel()` automatically and fails closed on integrity or hygiene errors.

## [0.1.0] - 2026-12-30

### Added
- Pure-Python PEP 517 and PEP 660 build backend (`build-backend = "pyblood"`) with zero heavy dependencies (`tomli` only on Python < 3.11).
- C11 header parser for Blood's `--emit-header` output supporting `@export` prototypes, `@export` constants (`bool`, signed/unsigned ints, `UINT64_C`, `INT64_C`), `@repr(C)` structs/unions, enums, `_Static_assert`s, slice pointer+length pairs, scalar out-params, `const char *`, and the five `<prefix>_*` runtime trap hooks.
- C11 `Py_LIMITED_API` (`abi3`) shim codegen with automatic version selection: `0x030A0000` (`cp310-abi3`) for scalar and read-only `[u8]` extensions, and `0x030B0000` (`cp311-abi3`) when typed or mutable `Py_buffer` slices are required.
- PEP 489 multi-phase module initialization, `METH_NOARGS`/`METH_FASTCALL` bindings, optional `Py_BEGIN_ALLOW_THREADS` GIL release, strict scalar overflow checks, buffer format/itemsize validation, and Blood trap firewall translation into `BloodTrapError(RuntimeError)`.
- Static `.pyi` stub generator emitting `BloodTrapError`, constants, and typed function signatures.
- Two-stage compiler driver invoking `blood build` (`--emit staticlib` on Linux and macOS-arm64 with `BLOOD_NO_RELR=1`/`BLOOD_CPU=generic`, `--emit cdylib` on Windows x64 and macOS-x64) and linking the C11 shim via MSVC `cl.exe` (via `vswhere`/`vcvars64.bat`), `clang`, or `cc` against `python3.lib` on Windows.
- Deterministic PEP 427 `.whl` and PEP 517 `.tar.gz` builders with Mach-O `LC_BUILD_VERSION` reader (enforcing Blood's `14.4` macOS floor).
- CLI commands: `pyblood init`, `pyblood inspect-header`, `pyblood doctor`, `pyblood develop`, `pyblood build`, and `pyblood bench`.
- Sample `examples/fastmath` Blood package using verified Blood `v0.0.28` syntax.
- Unit test suite plus live native C11 `abi3` compile and import tests (`0x030A0000` and `0x030B0000`).
