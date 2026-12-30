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
- [ ] End-to-end live Blood -> CPython wheel compile and import verification via `blood` / `bloodup`.
- [ ] Refined Windows sibling DLL loader (`os.add_dll_directory`) and wheel audit check confirming companion `<mod>_blood.dll` bundling.
- [ ] Explicit `BLOOD_NO_RELR=1` / `BLOOD_CPU=generic` / `--native-cpu` controls and macOS deployment target tagger tests on real Mach-O binaries.
- [ ] Faster incremental `pyblood develop` loop skipping unchanged headers/artifacts.

## Cycle 3 (`v0.3.0`)
- [ ] Sink-callback single-pass `str`/`bytes` returns.
- [ ] `fails` error-channel mapping into typed Python exception subclasses.
- [ ] `std.hot.try_box_new_shared` Python class (`PyType_Spec` + `tp_dealloc`) codegen.
- [ ] Free-threaded Python (`3.13t`/`3.14t` `Py_MOD_GIL_NOT_USED`) opt-in support.

## Cycle 4 (`v0.4.0`)
- [ ] Optional Blood helper package (`@derive(pyblood.Export)` matching `tools/blood-swift`).
- [ ] Reproducible Python vs Blood vs Cython/NumPy benchmark suite (`docs/bench.py`).
- [ ] `cibuildwheel` + `TargetZero1/bloodup@v1` scaffold template.
- [ ] `docs/LAUNCH.md` drafts.

## Milestone (`v1.0.0`)
- [ ] Hardened release across Windows, Linux, and macOS plus PyPI publish checklist.
