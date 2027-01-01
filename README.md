<p align="center"><img src="https://raw.githubusercontent.com/TargetZero1/pyblood/main/docs/logo.png" alt="PyBlood" width="104"></p>

<h1 align="center">PyBlood</h1>

<p align="center"><b>Native Blood speed, imported straight into Python.</b><br>A pure-Python PEP 517/660 build backend, C11 <code>abi3</code> shim generator, and <code>.pyi</code> stub emitter for the Blood programming language.</p>

<p align="center">
  <a href="https://github.com/TargetZero1/pyblood/releases/latest"><img src="https://img.shields.io/github/v/release/TargetZero1/pyblood?style=for-the-badge&amp;logo=github&amp;label=release&amp;color=e5484d" alt="Latest release"></a>
  <a href="https://github.com/TargetZero1/pyblood/releases"><img src="https://img.shields.io/github/downloads/TargetZero1/pyblood/total?style=for-the-badge&amp;label=downloads&amp;color=2563eb" alt="Downloads"></a>
  <a href="https://github.com/TargetZero1/pyblood/stargazers"><img src="https://img.shields.io/github/stars/TargetZero1/pyblood?style=for-the-badge&amp;logo=github&amp;color=eab308" alt="Stars"></a>
  <a href="https://github.com/TargetZero1/bloodup"><img src="https://img.shields.io/badge/BloodUp-toolchain-7c3aed?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="BloodUp toolchain manager"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows%20%7C%20Linux%20%7C%20macOS-x64%20%2F%20arm64-0078D4?style=flat-square" alt="Platforms">
  <img src="https://img.shields.io/badge/Python-%3E%3D%203.10-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/abi3-cp310%20%2F%20cp311%20%2F%203.13t-16a34a?style=flat-square" alt="abi3 cp310, cp311, and free-threaded">
  <img src="https://img.shields.io/badge/PEP-517%20%26%20660-22c55e?style=flat-square" alt="PEP 517 and 660">
  <img src="https://img.shields.io/badge/deps-zero%20heavy-a855f7?style=flat-square" alt="Zero heavy dependencies">
  <img src="https://img.shields.io/badge/license-MIT-555?style=flat-square" alt="MIT License">
</p>

<p align="center">
  <a href="https://github.com/TargetZero1/pyblood/releases/latest"><b>Download latest</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#why-pyblood">Why PyBlood</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#type-mapping-and-cli">Type mapping</a> ·
  <a href="#cli-and-configuration">CLI</a> ·
  <a href="#security-and-abi-safety">Security &amp; ABI</a> ·
  <a href="#roadmap-and-community">Roadmap</a>
</p>

> [!NOTE]
> **Official releases only.** Official PyBlood artifacts are published only at [github.com/TargetZero1/pyblood/releases/latest](https://github.com/TargetZero1/pyblood/releases/latest) with `SHA256SUMS.txt`.
>
> Upstream [anomalyco/blood](https://github.com/anomalyco/blood) (`v0.0.30`, tracked through commit `d11d000`) is pre-alpha with no backward compatibility before `1.0`. PyBlood stays decoupled behind Blood's compiler-verified `--emit-header` C ABI boundary so upstream syntax churn does not break your Python packaging pipeline. Blood `v0.0.29` guarded `BLOOD_ALIGNAS`/`BLOOD_ALIGN` header macros (`#13289`), native image pinning (`#13310`), `v0.0.30` non-Windows AArch64 Clang 18+ / Apple Clang 17+ checks, `87de5da` incoming `bool > 1` trapping, and `d11d000` trap-mode notes are already reflected.

<details>
<summary><b>Table of contents</b></summary>

- [Why PyBlood](#why-pyblood)
- [See it in 30 seconds](#see-it-in-30-seconds)
- [Quick start](#quick-start)
- [Install](#install)
- [How it works](#how-it-works)
- [Benchmarks](#benchmarks)
- [Type mapping and CLI](#type-mapping-and-cli)
- [CLI and configuration](#cli-and-configuration)
- [Security and ABI safety](#security-and-abi-safety)
- [Current limitations](#current-limitations)
- [Roadmap and community](#roadmap-and-community)
- [Star History](#star-history)
- [Contributors](#contributors)
- [For developers](#for-developers)
- [License](#license)

</details>

## Why PyBlood

<p align="center"><b>Pure-Python wheel</b> · <b>0</b> heavy deps · <b>8</b> CLI commands · <b>cp310 / cp311 / 3.13t</b> · <b>PyType_Spec</b> classes · <b>BloodTrapError</b> firewall</p>

<table>
<tr>
<td width="33%" valign="top"><b>Zero-copy buffers &amp; slices</b><br>Pass <code>bytes</code>, <code>bytearray</code>, <code>str</code>, <code>memoryview</code>, <code>array</code>, or contiguous NumPy arrays straight to Blood slices (<code>[u8]</code>, <code>[f64]</code>, <code>mut [f64]</code>) via <code>Py_buffer</code> with automatic <code>cp310</code> vs <code>cp311</code> selection.</td>
<td width="33%" valign="top"><b>Safe trap firewall</b><br>Blood traps unwind through Blood's <code>_setjmp</code> firewall and surface as Python <code>BloodTrapError(RuntimeError)</code> exceptions instead of crashing the interpreter. <code>--rt-prefix</code> isolates multiple extensions in one process.</td>
<td width="33%" valign="top"><b>Zero <code>setup.py</code>, zero bootstrap</b><br>Pure-Python PEP 517/660 backend (<code>build-backend = "pyblood"</code>) runs anywhere with Python 3.10+. User extensions still compile to 100% native LLVM Blood code linked via a thin C11 shim.</td>
</tr>
<tr>
<td width="33%" valign="top"><b>Automatic <code>.pyi</code> type stubs</b><br>Every build emits a PEP 484 stub alongside the native extension with typed signatures, sink <code>str</code>/<code>bytes</code> returns, <code>BloodError</code> subclasses, <code>std.hot</code> handle classes, and <code>BloodTrapError</code>.</td>
<td width="33%" valign="top"><b>GIL release &amp; free-threading</b><br>Calls wrap Blood execution in <code>Py_BEGIN_ALLOW_THREADS</code> by default, use <code>METH_FASTCALL</code>/<code>METH_NOARGS</code>, support opt-in <code>free-threaded = true</code> (<code>Py_MOD_GIL_NOT_USED</code>), and store state per PEP 489 module instance.</td>
<td width="33%" valign="top"><b>Pairs with BloodUp</b><br><code>pyblood doctor</code> checks Python headers, Windows <code>python3.lib</code>, MSVC/Clang, <code>LongPathsEnabled</code>, ambient <code>INCLUDE</code>, and points directly to <a href="https://github.com/TargetZero1/bloodup">BloodUp</a> for toolchain installs.</td>
</tr>
</table>

## See it in 30 seconds

Write Blood functions with `@export` (`examples/fastmath/src/lib.blood`, verified `v0.0.28` syntax):

```blood
namespace fastmath;

@export("FASTMATH_VERSION_CODE")
pub const VERSION_CODE: u32 = 1u32

@export("fastmath_add")
pub fn add(a: i64, b: i64) -> i64 {
    a + b
}

@export("fastmath_dot")
pub fn dot(xs: [f64], ys: [f64]) -> f64 {
    let n: u64 = if xs.len() < ys.len() { xs.len() } else { ys.len() }
    loop (i: u64 = 0u64, acc: f64 = 0.0) {
        if i >= n { break acc }
        continue(i + 1u64, acc + xs[i] * ys[i])
    }
}

@export("fastmath_scale_inplace")
pub fn scale_inplace(mut xs: [f64], factor: f64) {
    loop (i: u64 = 0u64) {
        if i >= xs.len() { break }
        xs[i] = xs[i] * factor
        continue(i + 1u64)
    }
}

@export("fastmath_divmod")
pub fn divmod(a: i64, b: i64, mut rem: i64) -> i64 {
    rem = a % b
    a / b
}

@export("fastmath_checked_div")
pub fn checked_div(a: i64, b: i64) -> i64 {
    a / b
}
```

Build and import from Python:

```sh
pyblood develop --release
```

```python
import array
import fastmath

assert fastmath.FASTMATH_VERSION_CODE == 1
assert fastmath.add(20, 22) == 42

a = array.array("d", [1.0, 2.0, 3.0])
b = array.array("d", [4.0, 5.0, 6.0])
assert fastmath.dot(a, b) == 32.0

fastmath.scale_inplace(a, 2.5)
assert list(a) == [2.5, 5.0, 7.5]

assert fastmath.divmod(17, 5) == (3, 2)

try:
    fastmath.checked_div(10, 0)
except fastmath.BloodTrapError as exc:
    print(exc)  # [blood trap ...] division by zero
```

## Quick start

```sh
# 1. Install PyBlood from the latest release wheel (or see Install below)
pip install https://github.com/TargetZero1/pyblood/releases/download/v1.0.0/pyblood-1.0.0-py3-none-any.whl

# 2. Install Blood with BloodUp and check your environment
bloodup install latest
pyblood doctor

# 3. Scaffold, develop, and package a new extension
pyblood init fastmath
cd fastmath
pyblood develop --release
pyblood build --wheel --sdist
```

## Install

Requires Python 3.10+ (`tomli` is installed automatically on Python 3.10; Python 3.11+ uses stdlib `tomllib` with zero runtime dependencies).

### Direct downloads (`v1.0.0`)

Download from the [latest GitHub release](https://github.com/TargetZero1/pyblood/releases/latest). Every release includes `SHA256SUMS.txt`.

| Artifact | File | Size |
| :--- | :--- | :---: |
| Universal wheel | `pyblood-1.0.0-py3-none-any.whl` | 62.4 KB |
| Source distribution | `pyblood-1.0.0.tar.gz` | 344.1 KB |
| Checksums | `SHA256SUMS.txt` | 184 B |

Verify integrity after downloading:

```powershell
# Windows (PowerShell)
Get-FileHash .\pyblood-1.0.0-py3-none-any.whl -Algorithm SHA256
```

```sh
# Linux / macOS
sha256sum -c SHA256SUMS.txt --ignore-missing
```

PyPI upload follows the checklist in [docs/PYPI.md](docs/PYPI.md).

## How it works

PyBlood uses a **two-stage C11 `Py_LIMITED_API` bridge** instead of trying to invoke CPython headers directly from `blood build --emit cdylib` (which hits Blood's strict `pkg_link_ok` allowlist, Linux `-Wl,--no-undefined`, and Windows/Intel Mac `--emit staticlib` gaps). Full rationale lives in [docs/adr/001-two-stage-abi3-architecture.md](docs/adr/001-two-stage-abi3-architecture.md).

```mermaid
flowchart LR
    B["Blood Package<br/>src/lib.blood"] --> S1["Stage 1: blood build<br/>--rt-prefix &amp; --emit-header"]
    S1 --> H["Verified C11 Header<br/>&lt;mod&gt;_blood.h"]
    S1 --> L["Native Blood Core<br/>.a / .dll + .lib"]
    H --> S2["Stage 2: PyBlood Codegen<br/>Parser + C11 + .pyi"]
    S2 --> C["&lt;ext&gt;_py.c<br/>Py_LIMITED_API"]
    S2 --> P["&lt;ext&gt;.pyi<br/>PEP 484 stub"]
    C --> S3["Stage 3: Host C Linker<br/>MSVC / Clang / cc"]
    L --> S3
    S3 --> W["abi3 Wheel / Editable<br/>.pyd or .abi3.so"]
```

### Platform build matrix

| Platform | Blood emit mode | Portability env vars | Host C link | Wheel tag example |
| :--- | :--- | :--- | :--- | :--- |
| Linux `x86_64` / `arm64` | `--emit staticlib` | `BLOOD_NO_RELR=1`, `BLOOD_CPU=generic` | `-fPIC -shared -lm -ldl -lpthread` (no `libpython`) | `cp311-abi3-manylinux_2_28_x86_64` |
| macOS `arm64` | `--emit staticlib` | `MACOSX_DEPLOYMENT_TARGET=14.4` (floor) | `-bundle -undefined dynamic_lookup` | `cp311-abi3-macosx_14_4_arm64` |
| Windows `x64` | `--emit cdylib` + `.lib` | `os.add_dll_directory` sibling loader | MSVC `cl /std:c11` or `clang`, link `python3.lib` | `cp311-abi3-win_amd64` |
| macOS `x64` | `--emit cdylib` | `MACOSX_DEPLOYMENT_TARGET=14.4` (floor) | `-bundle -undefined dynamic_lookup` | `cp311-abi3-macosx_14_4_x86_64` |

### Automatic `abi3` floor selection

Verified against CPython 3.12 Limited API headers (`Include/pybuffer.h`, `Include/methodobject.h`):

- **`cp310-abi3` (`0x030A0000`)**: emitted automatically when exports only use scalars, `const char *`, out-params, or read-only `[u8]` (`bytes`/`bytearray`/`str`).
- **`cp311-abi3` (`0x030B0000`)**: emitted automatically when exports use typed slices (`[f64]`, `[i32]`, etc.) or mutable slices (`mut [T]`), which require `Py_buffer`.

## Benchmarks

Measured via `python docs/bench.py --json docs/bench_results.json` on Windows 11 AMD64, Python 3.12.10, MSVC (`20,992 B` native `.pyd`, median of 5 runs). This compiles PyBlood's real C11 `abi3` shim (`0x030B0000`, `METH_FASTCALL`, GIL release, `Py_buffer`, `PyType_Spec`, sink callback) against a native C kernel implementing the exact `examples/fastmath` + `Counter` ABI.

| Benchmark | Size | PyBlood (`abi3`) | Pure Python | Speedup vs Python | Stdlib | NumPy |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `dot` | `100,000 f64` | **0.0935 ms** | 7.1831 ms | **76.82x** | 3.7952 ms (`sumprod`) | 0.2712 ms |
| `scale_inplace` | `100,000 f64` | **0.0230 ms** | 11.7521 ms | **510.96x** | - | 0.0246 ms |
| `count_byte` | `1 MiB` | **0.6905 ms** | 29.9968 ms | **43.44x** | 0.5835 ms (`bytes.count`) | - |
| `add` | `1 call` | 0.0002 ms | 0.0000 ms | - | - | - |
| `greet_sink_str` | `1 call` | 0.0003 ms | 0.0000 ms | - | - | - |
| `counter_100_adds` | `with` + 100 calls | 0.0183 ms | 0.0080 ms | 0.44x | - | - |

Tight array and buffer loops win big because `Py_buffer` hands Blood a zero-copy pointer with the GIL released. Tiny per-call loops pay GIL release/reacquire plus trap-check overhead on every call, so batch work inside native functions when latency matters.

## Type mapping and CLI

| Blood signature | Emitted C11 parameter | Python input / return | `.pyi` stub type | `abi3` floor |
| :--- | :--- | :--- | :--- | :---: |
| `i8..i64`, `u8..u64`, `CLong`, `CSize` | `intN_t`, `uintN_t`, `size_t` | `int` (range-checked) | `int` | `3.10` |
| `f32`, `f64` | `float`, `double` | `float` | `float` | `3.10` |
| `bool` | `bool` | `bool` | `bool` | `3.10` |
| `CStr` | `const char *` | `str` (UTF-8) | `str` | `3.10` |
| `[u8]` | `const uint8_t *ptr, size_t len` | `bytes \| bytearray \| str` (+ `Py_buffer` on `3.11+`) | `bytes \| bytearray \| str \| memoryview` | `3.10` |
| `[bool]`, `mut [bool]` | `const bool *` / `bool *` | contiguous `Py_buffer` (`0`/`1` checked) | `memoryview \| bytearray \| Any` | `3.11` |
| `[T]` (`T != u8`) | `const T *ptr, size_t len` | contiguous readable `Py_buffer` | `memoryview \| bytearray \| Any` | `3.11` |
| `mut [T]` | `T *ptr, size_t len` | contiguous writable `Py_buffer` | `memoryview \| bytearray \| Any` | `3.11` |
| `mut x: T` (scalar out-param) | `T *x` | returned value or tuple `(ret, out...)` | `T` or `tuple[...]` | `3.10` |
| sink callback (`*str`/`*utf8` or `const char *`) | `void (*cb)(const uint8_t *\|const char *, size_t, void *), void *ctx` | returned `str` (single-pass C buffer, GIL-free) | `str` | `3.10` |
| sink callback (bytes) | `void (*cb)(const uint8_t *, size_t, void *), void *ctx` | returned `bytes` (single-pass C buffer, GIL-free) | `bytes` | `3.10` |
| `fails` / `err_out` (`err_code`, `out_err`, `err_out`, `error_code`) | `int32_t *` / `uint32_t *` | raises `BloodError` or mapped subclass | hidden from params | `3.10` |
| `std.hot` handle pairs (`<stem>_new` / `<stem>_drop`) | integer handle + methods | `PyType_Spec` class (`.close()`, `with`, `tp_dealloc`) | `class Name:` | `3.10` |
| `@export("NAME") const` | `#define NAME <val>` | module constant | `int` or `bool` | `3.10` |

## CLI and configuration

<details>
<summary><b>All 8 CLI commands</b></summary>

| Command | What it does |
| :--- | :--- |
| `pyblood init <name> [--dir PATH] [--min-python 3.10\|3.11] [--with-ci]` | Scaffold a starter Blood + Python extension project (optionally adding a `cibuildwheel` + `TargetZero1/bloodup@v1` workflow). |
| `pyblood ci-template [--name NAME] [--min-python VER] [--free-threaded] [--out PATH]` | Emit a consumer GitHub Actions `cibuildwheel` + `TargetZero1/bloodup@v1` workflow template. |
| `pyblood inspect-header <header.h> [--symbol-prefix PFX] [--json]` | Parse and inspect a Blood-emitted header: constants, records, enums, functions, trap hooks, and resolved `Py_LIMITED_API` floor. |
| `pyblood doctor [--json]` | Diagnose Python version, `Python.h`, Windows `python3.lib`, `blood`, `bloodup`, host C compiler, `LongPathsEnabled`, and ambient `INCLUDE`. |
| `pyblood develop [--project DIR] [--release] [--native-cpu] [--force]` | Incrementally compile the extension and `.pyi` stub into the Python source tree (skips unchanged builds unless `--force` is passed). |
| `pyblood build [--project DIR] [--out-dir dist] [--wheel] [--sdist] [--native-cpu] [--no-relr] [--blood-cpu CPU]` | Build and automatically audit deterministic PEP 427 `.whl` and/or PEP 517 `.tar.gz` artifacts. |
| `pyblood audit <wheel.whl> [--json]` | Verify wheel `RECORD` SHA-256 digests, Windows sibling `*_blood.dll` + `os.add_dll_directory` loader, stray build files, and privacy leaks. |
| `pyblood bench [--project DIR]` | Build a release extension and report output size, `abi3` floor, and build duration. |

</details>

<details>
<summary><b><code>pyproject.toml</code> configuration reference</b></summary>

```toml
[build-system]
requires = ["pyblood>=0.1.0"]
build-backend = "pyblood"

[project]
name = "fastmath"
version = "0.1.0"
requires-python = ">=3.11"

[tool.pyblood]
module-name = "fastmath"
extension-name = "_fastmath"
rt-prefix = "fastmath"
symbol-prefix = "fastmath_"
python-source = "python"
blood-package = "."
min-python = "3.11"
release-gil = true
free-threaded = false
auto-classes = true
native-cpu = false
blood-cpu = "generic"
cflags = []
ldflags = []

[tool.pyblood.errors]
base-name = "BloodError"
message-fn = "fastmath_err_msg"

[tool.pyblood.errors.codes]
"1" = "NotFoundError"
"2" = "InvalidInputError"

[tool.pyblood.classes.Counter]
prefix = "fastmath_counter"
handle-type = "uint64_t"
```

</details>

## Security and ABI safety

Full details live in [`SECURITY.md`](SECURITY.md).

- **Input validation at the C boundary:** generated shims validate argument counts, signed/unsigned integer bounds (raising `OverflowError`), `Py_buffer` itemsize/format classes (raising `TypeError`), and `[bool]`/`mut [bool]` byte values (`0` or `1` only, raising `ValueError` to match Blood `a524c11` and `87de5da`).
- **Trap firewall kept on by default:** Blood `d11d000` allows `--trap abort` on native libraries (which removes `_setjmp` and executes `@llvm.trap()` / `SIGILL` on trap). PyBlood keeps Blood's unwinding trap firewall enabled by default so traps become `BloodTrapError` instead of killing the Python interpreter.
- **Memory and GIL safety:** empty buffers always pass `NULL, 0` into Blood, every acquired `Py_buffer` is released on all exit paths, and traps are captured on the same thread before returning Python control.
- **Multi-extension isolation:** `rt-prefix` values are validated against Blood's exact `rt_prefix_ok` rules (ASCII letter start, 1 to 32 chars, no trailing `_`) so multiple PyBlood extensions can be imported into one interpreter without colliding on `blood_*` symbols.
- **Clean release artifacts:** builds apply `/d1trimfile` (MSVC) and `-fmacro-prefix-map` (Clang/GCC), and `scripts/build-release.ps1` runs an automated privacy scan verifying zero local path leaks in every wheel and sdist alongside `SHA256SUMS.txt`.

## Current limitations

- **Released `blood` binary test pending:** `v0.2.0` through `v1.0.0` verify the full `blood` CLI -> native DLL + import `.lib` -> `.pyd` -> `.whl` -> `pyblood audit` -> `os.add_dll_directory` import -> incremental `develop` loop end-to-end using a fake `blood` compiler shim (including sink callbacks, error subclasses, and `PyType_Spec` handle classes). Running against a released `blood` binary requires installing `blood` + `clang` via BloodUp on the host.
- **No compiler proc-macro `@derive` yet:** Blood `v0.0.30` does not expose user-defined proc-macro `@derive` attributes to external packages, so [`packages/blood-py/`](packages/blood-py/README.md) provides `ERR_*` constants and documented wire conventions while PyBlood derives bindings straight from `--emit-header`.
- **Windows and macOS-x64 DLL layout:** Blood does not yet support `--emit staticlib` on `windows-x64`, `windows-arm64`, or `macos-x64`, so PyBlood bundles `<mod>_blood.dll` / `.dylib` beside the extension and loads it via `os.add_dll_directory` on Windows.
- **PyPI upload pending maintainer run:** `v1.0.0` ships the full PyPI checklist in [docs/PYPI.md](docs/PYPI.md); install directly from GitHub Releases with `SHA256SUMS.txt` until uploaded.

## Roadmap and community

- **Shipped:** `v0.1.0` (header parser, `abi3` C11 codegen, `.pyi` stubs, PEP 517/660 backend, compiler driver, wheel/sdist builders, CLI, `examples/fastmath`, unit + live `abi3` tests), `v0.2.0` (`pyblood audit`, automatic wheel auditing, `BLOOD_NO_RELR`/`BLOOD_CPU`/`--no-relr`/`--blood-cpu` controls, BloodUp toolchain fallback, fat Mach-O reader, incremental `develop` cache, `[bool]` slice validation, E2E DLL -> `.pyd` -> `.whl` -> import test), `v0.3.0` (sink-callback `str`/`bytes` returns, `fails` error-channel exception mapping, `std.hot` `PyType_Spec` classes, opt-in free-threaded `Py_MOD_GIL_NOT_USED`, Blood `v0.0.29` `BLOOD_ALIGNAS` header compatibility), `v0.4.0` (`packages/blood-py` helper package, `docs/bench.py` + `docs/bench_results.json`, `cibuildwheel` + `TargetZero1/bloodup@v1` template, `pyblood ci-template` / `init --with-ci`, Blood `v0.0.30` AArch64 Clang floor check, `docs/LAUNCH.md`), `v1.0.0` (`pyblood --version`, isolated wheel integrity/import tests, `docs/PYPI.md` publish runbook + `1.x` compatibility contract, Blood `d11d000` / `87de5da` trap-mode & `bool` notes).
- **Links:** [PyPI Checklist](docs/PYPI.md) · [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Issues](https://github.com/TargetZero1/pyblood/issues/new/choose) · [BloodUp](https://github.com/TargetZero1/bloodup)

## Star History

<p align="center">
  <a href="https://star-history.com/#TargetZero1/pyblood&amp;Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=TargetZero1/pyblood&amp;type=Date&amp;theme=dark">
      <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=TargetZero1/pyblood&amp;type=Date">
      <img alt="Star history chart for TargetZero1/pyblood" src="https://api.star-history.com/svg?repos=TargetZero1/pyblood&amp;type=Date" width="100%">
    </picture>
  </a>
</p>

## Contributors

<p align="center">Thanks to everyone who helps build, test, and improve PyBlood.</p>
<p align="center">
  <a href="https://github.com/TargetZero1/pyblood/graphs/contributors">
    <img src="https://contrib.rocks/image?repo=TargetZero1/pyblood" alt="PyBlood contributors">
  </a>
</p>

## For developers

```text
pyblood/
├── src/pyblood/           PEP 517/660 backend, header parser, C11/.pyi codegen, driver, CLI
├── examples/fastmath/     Sample Blood v0.0.28 extension package
├── packages/blood-py/     Optional Blood helper package (ERR_* codes and conventions)
├── templates/             Consumer cibuildwheel + TargetZero1/bloodup@v1 workflow template
├── tests/                 Unit tests + live native C11 abi3 3.10/3.11 compile & import tests
├── scripts/               Local release packager and privacy path-leak scanner
└── docs/                  ADR 001, roadmap, bench.py, launch kit, and brand assets
```

Run checks and build locally:

```sh
python -m unittest discover -s tests -v
uvx ruff check src tests
uvx ruff format --check src tests
```

On Windows, run `powershell -ExecutionPolicy Bypass -File scripts\build-release.ps1` to stage `pyblood-<version>-py3-none-any.whl`, `pyblood-<version>.tar.gz`, and `SHA256SUMS.txt` with privacy leak verification.

## License

MIT. See [LICENSE](LICENSE).
