# PyBlood Launch Kit

Plain, honest drafts for launching PyBlood once `v1.0.0` (or a tested release against a published `blood` binary) is ready. Zero hype, zero em-dashes, and community-rule safe.

## Pre-launch checklist

- Confirm `uvx ruff check src tests` and `uvx ruff format --check src tests` pass with 0 errors/diffs.
- Confirm `python -m unittest discover -s tests -v` passes 100% (including live native MSVC `/W4` E2E tests).
- Confirm `scripts/build-release.ps1` reports 0 privacy path leaks and valid `SHA256SUMS.txt`.
- Confirm a live run against an installed `blood` binary (via BloodUp) is tested before claiming end-to-end compiler support on a new platform.
- Confirm `docs/bench_results.json` matches the latest `python docs/bench.py --json docs/bench_results.json` output.
- Confirm `docs/logo.png` and `docs/social.png` render cleanly in GitHub preview.

---

## Show HN

**Title:**
`Show HN: PyBlood - Pure-Python PEP 517 abi3 wheel builder for the Blood language`

**Comment:**
Hi HN, I built **PyBlood** to let Python projects call native functions and stateful handle objects written in Blood (`anomalyco/blood`) without writing `setup.py` or fighting Python-version-specific builds.

Trying to link CPython straight from `blood build --emit cdylib` hits four hard constraints in Blood's current linker policy: `pkg_link_ok` rejects arbitrary Python `-I`/`-L` paths and `-undefined dynamic_lookup`, Linux `cdylib` hardcodes `-Wl,--no-undefined`, `--emit staticlib` does not cover Windows or Intel Mac yet, and Linux wheels need `BLOOD_NO_RELR=1` plus `BLOOD_CPU=generic` for `manylinux_2_28`.

PyBlood works around all four with a two-stage C11 `Py_LIMITED_API` bridge:
1. Stage 1 runs `blood build` with `--rt-prefix <mod> --emit-header <mod>_blood.h`.
2. Stage 2 parses the compiler-verified header and emits a C11 `abi3` shim (`cp310-abi3` for scalars/`[u8]`, `cp311-abi3` when `Py_buffer` is needed) plus a PEP 484 `.pyi` stub.
3. Stage 3 links with the host C compiler (MSVC `cl` against `python3.lib` on Windows, `clang`/`cc` on POSIX) and packages a deterministic PEP 427 wheel, running `pyblood audit` fail-closed.

What `v0.4.0` includes:
- Pure-Python PEP 517/660 backend (`build-backend = "pyblood"`), zero heavy runtime deps.
- Automatic `Py_buffer` slice lowering, GIL release (`Py_BEGIN_ALLOW_THREADS`), and trap firewall mapped to `BloodTrapError(RuntimeError)`.
- Single-pass sink callbacks returning Python `str`/`bytes`, `[tool.pyblood.errors]` exception subclass mapping, `std.hot` handle classes (`PyType_Spec` + `tp_dealloc` + context manager), and opt-in free-threaded Python (`3.13t`/`3.14t` `Py_MOD_GIL_NOT_USED`).
- Optional `packages/blood-py` helper package, `pyblood ci-template` (`cibuildwheel` + `TargetZero1/bloodup@v1`), and `pyblood doctor` (including Blood `v0.0.30`'s non-Windows AArch64 Clang 18+ / Apple Clang 17+ check).

Measured on Windows 11 x64 (`Python 3.12.10`, MSVC, `21 KB` native `.pyd`, median of 5 runs via `docs/bench.py` using PyBlood's real C11 `abi3` shim against a native C kernel matching the `examples/fastmath` ABI):
- `dot` (`100,000 f64`): `0.0935 ms` vs `7.1831 ms` pure Python (`76.8x`), `3.7952 ms` `math.sumprod`, `0.2712 ms` NumPy.
- `scale_inplace` (`100,000 f64`): `0.0230 ms` vs `11.7521 ms` pure Python (`511.0x`), `0.0246 ms` NumPy.
- `count_byte` (`1 MiB`): `0.6905 ms` vs `29.9968 ms` pure Python (`43.4x`), `0.5835 ms` `bytes.count`.
- Trade-off: `100` trivial `Counter.add` calls inside a `with` block take `0.0183 ms` vs `0.0080 ms` pure Python because each call releases and reacquires the GIL and checks the trap hook.

Current limitations:
- Blood is pre-alpha; end-to-end tests in this repo compile real native DLLs + `.pyd` extensions through a fake `blood` CLI shim until `blood` is installed on the host.
- Not yet published to PyPI (planned for `v1.0.0`).

Repo: https://github.com/TargetZero1/pyblood

---

## `r/Python` (Pinned Monthly Showcase Thread ONLY)

> `r/Python` removes standalone repo showcase posts and routes them to the pinned monthly Showcase Thread.

```text
**PyBlood** - a small pure-Python PEP 517/660 build backend that turns Blood (`anomalyco/blood`) functions and handle objects into native Python `abi3` wheels with generated `.pyi` stubs.

Instead of fighting `pkg_link_ok` or platform linker flags directly inside Blood, it takes Blood's `--emit-header` C file, emits a thin `Py_LIMITED_API` C11 shim (`cp310-abi3` or `cp311-abi3` when `Py_buffer` is used), links with your host C compiler (`python3.lib` on Windows, no `libpython` on Linux), and audits the wheel.

Recent additions in v0.4.0: sink-callback `str`/`bytes` returns, typed error subclasses from `err_out`, `std.hot` handle classes (`PyType_Spec` + `tp_dealloc`), opt-in `Py_MOD_GIL_NOT_USED` free-threaded builds, `cibuildwheel` + BloodUp workflow templates, and a reproducible `docs/bench.py` suite.

GitHub: https://github.com/TargetZero1/pyblood
```

---

## `r/SideProject` (Strictly NO links, URLs, or domains)

**Title:**
`Built PyBlood, a small abi3 wheel builder for the Blood language`

**Body:**
I have been building a small tool called PyBlood to make it easy to call native code written in the Blood language from Python without writing setup scripts or maintaining separate wheels per Python version.

It is a pure-Python PEP 517 build backend with zero heavy dependencies. It reads the C header Blood already emits, generates a thin Limited API C11 wrapper plus static `.pyi` type stubs, links with the host C compiler, and audits the finished wheel for checksum integrity, missing Windows DLL loaders, stray build files, and local path leaks.

The latest release adds single-pass string and bytes sink returns, mapped exception subclasses, context-managed handle classes with automatic cleanup, opt-in free-threaded Python support, a `cibuildwheel` workflow template, and a small benchmark script. On a 100k-element float64 dot product, the generated shim runs in about 0.09 ms compared to 7.2 ms in pure Python, while honest overhead shows up on tiny per-call loops because each call releases the GIL and checks the trap hook.

Happy to answer questions about Python's Limited API, `Py_buffer`, or packaging native extensions on Windows.

---

## Blog / dev.to Walkthrough Outline

1. **Why Blood cannot link CPython directly yet:** the four compiler/linker rules (`pkg_link_ok`, Linux `-Wl,--no-undefined`, `--emit staticlib` gaps, `manylinux_2_28` env vars).
2. **Why a two-stage C11 `abi3` bridge works:** compiler-verified `--emit-header` as the single source of truth, automatic `0x030A0000` vs `0x030B0000` selection, and zero-bootstrap pure-Python backend.
3. **Safety details that actually matter:** `bool` buffer `0`/`1` validation (`#12716`), empty slice `NULL, 0`, `PyBuffer_Release` on every exit path, trap firewall -> `BloodTrapError`, `rt_prefix` isolation, and Windows `os.add_dll_directory`.
4. **v0.3.0 / v0.4.0 ABI patterns:** GIL-free `realloc`/`memcpy` sink callbacks, `err_out` -> `BloodError` subclasses, `PyType_Spec` + `METH_CLASS` (`PyType_GetModule`), and free-threaded `Py_MOD_GIL_NOT_USED`.
5. **Measured benchmarks and honest trade-offs:** full table from `docs/bench_results.json`, including where pure Python still wins (`add`, `100` trivial `Counter.add` calls).
6. **Releasing safely:** deterministic wheels, `pyblood audit`, `SHA256SUMS.txt`, and `cibuildwheel` + `TargetZero1/bloodup@v1`.
