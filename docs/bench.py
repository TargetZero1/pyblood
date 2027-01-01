"""Reproducible benchmark suite for PyBlood's C11 abi3 shim and native kernel ABI.

Compiles a temporary native extension using PyBlood's own header parser, C11
`Py_LIMITED_API` shim generator, and host C linker against a C kernel that
matches the exact `examples/fastmath` + v0.3.0 `Counter` / sink ABI. Runs all
timings in a fresh Python subprocess and optionally writes JSON results.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pyblood.codegen_c import generate_c_shim  # noqa: E402
from pyblood.compiler import CompileError, find_host_compiler, link_python_extension  # noqa: E402
from pyblood.header import parse_header_text  # noqa: E402

BENCH_HEADER = """#ifndef PBBENCH_BLOOD_H
#define PBBENCH_BLOOD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
extern int64_t pbbench_add(int64_t a, int64_t b);
extern double pbbench_dot(const double *xs_ptr, size_t xs_len, const double *ys_ptr, size_t ys_len);
extern void pbbench_scale_inplace(double *xs_ptr, size_t xs_len, double factor);
extern uint64_t pbbench_count_byte(const uint8_t *data_ptr, size_t data_len, uint8_t needle);
extern void pbbench_greet(const char *name, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx);
extern uint64_t pbbench_counter_new(int64_t start);
extern void pbbench_counter_drop(uint64_t handle);
extern void pbbench_counter_add(uint64_t handle, int64_t delta);
extern int64_t pbbench_counter_get(uint64_t handle);
extern int32_t pbbench_thread_enter(void);
extern void pbbench_thread_leave(void);
extern int32_t pbbench_last_trap_code(void);
extern const char *pbbench_last_trap_msg(void);
extern int32_t pbbench_cdylib_last_trap(void);
#ifdef __cplusplus
}
#endif
#endif
"""

BENCH_KERNEL_C = """#include <stddef.h>
#include <stdint.h>
#include <string.h>
static int32_t g_trap = 0;
static int64_t g_slots[64];
static int g_used[64];
int32_t pbbench_thread_enter(void) { return 0; }
void pbbench_thread_leave(void) {}
int32_t pbbench_last_trap_code(void) { return g_trap; }
const char *pbbench_last_trap_msg(void) { return g_trap ? "trap" : ""; }
int32_t pbbench_cdylib_last_trap(void) { return g_trap != 0; }
int64_t pbbench_add(int64_t a, int64_t b) { return a + b; }
double pbbench_dot(const double *xs_ptr, size_t xs_len, const double *ys_ptr, size_t ys_len) {
    size_t n = xs_len < ys_len ? xs_len : ys_len;
    double acc = 0.0;
    for (size_t i = 0; i < n; i++) {
        acc += xs_ptr[i] * ys_ptr[i];
    }
    return acc;
}
void pbbench_scale_inplace(double *xs_ptr, size_t xs_len, double factor) {
    for (size_t i = 0; i < xs_len; i++) {
        xs_ptr[i] *= factor;
    }
}
uint64_t pbbench_count_byte(const uint8_t *data_ptr, size_t data_len, uint8_t needle) {
    uint64_t count = 0;
    for (size_t i = 0; i < data_len; i++) {
        if (data_ptr[i] == needle) { count++; }
    }
    return count;
}
void pbbench_greet(const char *name, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx) {
    const char *prefix = "hello, ";
    out_str((const uint8_t *)prefix, strlen(prefix), ctx);
    out_str((const uint8_t *)name, strlen(name), ctx);
}
uint64_t pbbench_counter_new(int64_t start) {
    for (int i = 0; i < 64; i++) {
        if (!g_used[i]) {
            g_used[i] = 1;
            g_slots[i] = start;
            return (uint64_t)(i + 1);
        }
    }
    g_trap = 1;
    return 0;
}
void pbbench_counter_drop(uint64_t handle) {
    if (handle >= 1 && handle <= 64) { g_used[handle - 1] = 0; }
}
void pbbench_counter_add(uint64_t handle, int64_t delta) {
    if (handle >= 1 && handle <= 64 && g_used[handle - 1]) { g_slots[handle - 1] += delta; }
}
int64_t pbbench_counter_get(uint64_t handle) {
    return (handle >= 1 && handle <= 64 && g_used[handle - 1]) ? g_slots[handle - 1] : 0;
}
"""

RUNNER_SCRIPT = r"""
import array
import json
import math
import statistics
import sys
import time

ext_dir = sys.argv[1]
runs = int(sys.argv[2])
quick = sys.argv[3] == "1"
sys.path.insert(0, ext_dir)
import _pbbench

try:
    import numpy as np
except ImportError:
    np = None

def measure(fn, iters):
    fn()
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        for _ in range(iters):
            fn()
        samples.append((time.perf_counter() - t0) * 1000.0 / iters)
    return round(statistics.median(samples), 4)

n_vec = 8192 if quick else 100000
n_bytes = 16384 if quick else 1048576
scalar_iters = 5000 if quick else 100000
vec_iters = 5 if quick else 25
byte_iters = 5 if quick else 20
greet_iters = 2000 if quick else 50000

xs = array.array("d", [float(i % 97) * 0.25 for i in range(n_vec)])
ys = array.array("d", [float(i % 89) * 0.5 for i in range(n_vec)])
buf = (bytes(range(256)) * ((n_bytes // 256) + 1))[:n_bytes]

if np is not None:
    np_xs = np.frombuffer(xs, dtype=np.float64)
    np_ys = np.frombuffer(ys, dtype=np.float64)
    np_scale = np_xs.copy()

def py_dot(a, b):
    acc = 0.0
    for x, y in zip(a, b):
        acc += x * y
    return acc

def py_scale(a, f):
    for i in range(len(a)):
        a[i] *= f

def py_count(data, needle):
    c = 0
    for b in data:
        if b == needle:
            c += 1
    return c

class PyCounter:
    def __init__(self, start):
        self.v = start
    def add(self, d):
        self.v += d

def bench_py_counter():
    c = PyCounter(0)
    for _ in range(100):
        c.add(1)
    return c.v

def bench_pb_counter():
    with _pbbench.Counter(0) as c:
        for _ in range(100):
            c.add(1)
        return c.get()

assert abs(_pbbench.dot(xs, ys) - py_dot(xs, ys)) < 1e-6
assert _pbbench.count_byte(buf, 42) == buf.count(42)
assert _pbbench.greet("pyblood") == "hello, pyblood"

rows = []

def add_row(name, unit_desc, pb_ms, py_ms, stdlib_ms=None, numpy_ms=None):
    rows.append({
        "benchmark": name,
        "size": unit_desc,
        "pyblood_ms": pb_ms,
        "python_ms": py_ms,
        "speedup_vs_python": round(py_ms / pb_ms, 2) if pb_ms > 0 else None,
        "stdlib_ms": stdlib_ms,
        "numpy_ms": numpy_ms,
    })

add_row(
    "add",
    "1 call",
    measure(lambda: _pbbench.add(19, 23), scalar_iters),
    measure(lambda: 19 + 23, scalar_iters),
)
add_row(
    "dot",
    f"{n_vec} f64",
    measure(lambda: _pbbench.dot(xs, ys), vec_iters),
    measure(lambda: py_dot(xs, ys), vec_iters),
    stdlib_ms=measure(lambda: math.sumprod(xs, ys), vec_iters) if hasattr(math, "sumprod") else None,
    numpy_ms=measure(lambda: float(np.dot(np_xs, np_ys)), vec_iters) if np is not None else None,
)
xs_copy_pb = array.array("d", xs)
xs_copy_py = array.array("d", xs)
add_row(
    "scale_inplace",
    f"{n_vec} f64",
    measure(lambda: _pbbench.scale_inplace(xs_copy_pb, 1.0), vec_iters),
    measure(lambda: py_scale(xs_copy_py, 1.0), vec_iters),
    numpy_ms=measure(lambda: np_scale.__imul__(1.0), vec_iters) if np is not None else None,
)
add_row(
    "count_byte",
    f"{n_bytes} bytes",
    measure(lambda: _pbbench.count_byte(buf, 42), byte_iters),
    measure(lambda: py_count(buf, 42), byte_iters),
    stdlib_ms=measure(lambda: buf.count(42), byte_iters),
)
add_row(
    "greet_sink_str",
    "1 call",
    measure(lambda: _pbbench.greet("pyblood"), greet_iters),
    measure(lambda: "hello, " + "pyblood", greet_iters),
)
add_row(
    "counter_100_adds",
    "with + 100 calls",
    measure(bench_pb_counter, 200 if quick else 2000),
    measure(bench_py_counter, 200 if quick else 2000),
)

print(json.dumps(rows))
"""


def run_benchmarks(runs: int = 5, quick: bool = False) -> dict[str, Any]:
    cc = find_host_compiler()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        hdr_path = work / "pbbench_blood.h"
        hdr_path.write_text(BENCH_HEADER, encoding="utf-8")
        kernel_c = work / "pbbench_kernel.c"
        kernel_c.write_text(BENCH_KERNEL_C, encoding="utf-8")

        header = parse_header_text(BENCH_HEADER, header_path=hdr_path)
        shim = generate_c_shim(
            header=header,
            header_include=hdr_path.name,
            extension_stem="_pbbench",
            symbol_prefix="pbbench_",
            min_python=(3, 11),
            release_gil=True,
        )
        shim_c = work / "_pbbench_py.c"
        shim_c.write_text(shim.source, encoding="utf-8")

        out_dir = work / "ext"
        link = link_python_extension(
            shim_c=shim_c,
            header_dir=work,
            output_dir=out_dir,
            extension_stem="_pbbench",
            extra_c_sources=(kernel_c,),
            project_root=work,
            build_dir=work,
            compiler=cc,
        )
        proc = subprocess.run(
            [sys.executable, "-c", RUNNER_SCRIPT, str(out_dir), str(runs), "1" if quick else "0"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"benchmark runner failed:\n{proc.stdout}\n{proc.stderr}".strip())
        rows = json.loads(proc.stdout.strip())
        ext_bytes = link.extension_path.stat().st_size

    return {
        "note": (
            "Measured using PyBlood's real C11 abi3 shim (Py_LIMITED_API 0x030B0000, "
            "METH_FASTCALL, GIL release, Py_buffer, PyType_Spec, sink callback) linked "
            "against a C kernel matching the examples/fastmath + v0.3.0 Counter ABI. "
            "Blood LLVM backend uses the identical C ABI."
        ),
        "python": platform.python_version(),
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "compiler": cc.kind,
        "runs_per_bench": runs,
        "quick": quick,
        "numpy_installed": importlib.util.find_spec("numpy") is not None,
        "cython_installed": importlib.util.find_spec("cython") is not None,
        "extension_size_bytes": ext_bytes,
        "results": rows,
    }


def _print_table(data: dict[str, Any]) -> None:
    print(
        f"PyBlood abi3 benchmark ({data['os']} {data['arch']}, "
        f"Python {data['python']}, {data['compiler']}, "
        f"ext={data['extension_size_bytes']} B, median of {data['runs_per_bench']} runs)"
    )
    print(
        f"{'benchmark':<18} {'size':<16} {'pyblood ms':>10} {'python ms':>10} "
        f"{'vs py':>8} {'stdlib ms':>10} {'numpy ms':>10}"
    )
    for row in data["results"]:
        std = f"{row['stdlib_ms']:.4f}" if row["stdlib_ms"] is not None else "-"
        npv = f"{row['numpy_ms']:.4f}" if row["numpy_ms"] is not None else "-"
        sp = f"{row['speedup_vs_python']:.2f}x" if row["speedup_vs_python"] is not None else "-"
        print(
            f"{row['benchmark']:<18} {row['size']:<16} {row['pyblood_ms']:>10.4f} "
            f"{row['python_ms']:>10.4f} {sp:>8} {std:>10} {npv:>10}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PyBlood abi3 benchmarks")
    parser.add_argument("--runs", type=int, default=5, help="Timing runs per benchmark")
    parser.add_argument("--quick", action="store_true", help="Run smaller sizes for smoke tests")
    parser.add_argument("--json", default=None, help="Write JSON output to path")
    args = parser.parse_args(argv)
    try:
        data = run_benchmarks(runs=max(1, args.runs), quick=args.quick)
    except CompileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    _print_table(data)
    if args.json:
        out_path = Path(args.json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
