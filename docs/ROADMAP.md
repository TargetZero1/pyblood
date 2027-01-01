# Roadmap

PyBlood ships in focused vertical slices from a working PEP 517/660 `abi3` bridge to `v1.0.0`.

## Cycle 1 (`v0.1.0`)
- [x] Repo bootstrap, ADR 001, community kit, and local release script.
- [x] Pure-Python C11 header parser for Blood `--emit-header` output (`<mod>_blood.h`).
- [x] C11 `Py_LIMITED_API` shim codegen with automatic `0x030A0000` (`cp310-abi3`) vs `0x030B0000` (`cp311-abi3`) selection.
- [x] PEP 489 multi-phase init, `METH_NOARGS`/`METH_FASTCALL`, GIL release, scalar overflow checks, `Py_buffer` slice checks, out-param tuple returns, and `BloodTrapError`.
- [x] Static `.pyi` stub generator.
- [x] Two-stage compiler driver, Mach-O `LC_BUILD_VERSION` reader (floor `14.4`), PEP 427/517 wheel and sdist builders, PEP 517/660 backend.
- [x] CLI (`init`, `inspect-header`, `doctor`, `develop`, `build`, `bench`), `examples/fastmath`, unit tests, and live native C11 `abi3` compile+import tests.

## Cycle 2 (`v0.2.0`)
- [x] Wheel auditor (`pyblood audit`), Windows sibling DLL loader verification, and automatic fail-closed audit inside `build_wheel`.
- [x] Explicit `BLOOD_NO_RELR=1` / `BLOOD_CPU=generic` / `--no-relr` / `--blood-cpu` / `--native-cpu` controls and BloodUp toolchain fallback discovery.
- [x] Fat/universal Mach-O `LC_BUILD_VERSION` / `LC_VERSION_MIN_MACOSX` deployment target reader (floor `14.4`).
- [x] Fast incremental `pyblood develop` fingerprint cache with `--force` override.
- [x] Upstream `a524c11` (`#12716`) `[bool]` / `mut [bool]` byte validation raising `ValueError` on bytes `> 1`.
- [x] End-to-end `blood` CLI -> native DLL + `.pyd` -> `.whl` -> `audit_wheel` -> `import` integration test (real `blood` binary verification still pending `blood` + `clang` install on host).

## Cycle 3 (`v0.3.0`)
- [x] Sink-callback single-pass `str`/`bytes` returns (named or unnamed callbacks, `const uint8_t *` and `const char *`).
- [x] `fails` error-channel mapping into typed Python exception subclasses via `[tool.pyblood.errors]`.
- [x] `std.hot.try_box_new_shared` Python class (`PyType_Spec` + `tp_dealloc`) codegen with auto-discovery, explicit overrides, context manager, and `.close()`.
- [x] Free-threaded Python (`3.13t`/`3.14t` `Py_MOD_GIL_NOT_USED`) opt-in support and `cp31Xt-cp31Xt` wheel tags.
- [x] Upstream Blood `v0.0.29` header compatibility (`BLOOD_ALIGNAS` / `BLOOD_ALIGN` / function-like macros).

## Cycle 4 (`v0.4.0`)
- [x] Optional Blood helper package (`packages/blood-py/`, following `tools/blood-swift` opt-in layout with `ERR_*` constants and documented wire conventions).
- [x] Reproducible benchmark suite (`docs/bench.py`) and measured `docs/bench_results.json`.
- [x] `cibuildwheel` + `TargetZero1/bloodup@v1` scaffold template (`templates/cibuildwheel-bloodup.yml`, `pyblood ci-template`, `pyblood init --with-ci`).
- [x] Blood `v0.0.30` non-Windows AArch64 Clang 18+ / Apple Clang 17+ floor check in `pyblood doctor`.
- [x] `docs/LAUNCH.md` drafts.

## Milestone (`v1.0.0`)
- [x] Hardened `1.0.0` release with `pyblood --version`, isolated wheel metadata/import verification (`tests/test_v100_release.py`), `SECURITY.md` trap-mode documentation (`d11d000`, `87de5da`), and `Development Status :: 4 - Beta`.
- [x] PyPI publish checklist and `1.x` compatibility contract (`docs/PYPI.md`).
- [ ] Run end-to-end verification against a released `blood` binary installed via BloodUp and execute TestPyPI/PyPI upload when ready.
