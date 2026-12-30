# Changelog

All notable changes to PyBlood will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
