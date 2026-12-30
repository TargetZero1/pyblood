"""Live native C11 abi3 extension compile and import tests (3.10 and 3.11)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pyblood.codegen_c import generate_c_shim
from pyblood.codegen_pyi import generate_pyi_stub
from pyblood.compiler import CompileError, find_host_compiler, link_python_extension
from pyblood.header import parse_header

MOCK_FASTMATH_H = """#ifndef FASTMATH_BLOOD_H
#define FASTMATH_BLOOD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define FASTMATH_VERSION_CODE 1u
#ifdef __cplusplus
extern "C" {
#endif
extern int64_t fastmath_add(int64_t a, int64_t b);
extern uint64_t fastmath_count_byte(const uint8_t *data_ptr, size_t data_len, uint8_t needle);
extern double fastmath_dot(const double *xs_ptr, size_t xs_len, const double *ys_ptr, size_t ys_len);
extern void fastmath_scale_inplace(double *xs_ptr, size_t xs_len, double factor);
extern int64_t fastmath_divmod(int64_t a, int64_t b, int64_t *rem);
extern int64_t fastmath_checked_div(int64_t a, int64_t b);
extern int32_t fastmath_thread_enter(void);
extern void fastmath_thread_leave(void);
extern int32_t fastmath_last_trap_code(void);
extern const char *fastmath_last_trap_msg(void);
extern int32_t fastmath_cdylib_last_trap(void);
#ifdef __cplusplus
}
#endif
#endif
"""

MOCK_FASTMATH_C = """#include "fastmath_blood.h"
#include <stdio.h>

#if defined(_MSC_VER)
#define TLS __declspec(thread)
#else
#define TLS _Thread_local
#endif

static TLS int32_t g_trap_code = 0;
static TLS char g_trap_msg[256] = "";
static TLS int32_t g_attached = 0;

int32_t fastmath_thread_enter(void) { g_attached = 1; return 0; }
void fastmath_thread_leave(void) { g_attached = 0; }
int32_t fastmath_last_trap_code(void) { return g_trap_code; }
const char *fastmath_last_trap_msg(void) { return g_trap_msg; }
int32_t fastmath_cdylib_last_trap(void) { return g_trap_code != 0 ? 1 : 0; }

int64_t fastmath_add(int64_t a, int64_t b) {
    g_trap_code = 0;
    return a + b;
}

uint64_t fastmath_count_byte(const uint8_t *data_ptr, size_t data_len, uint8_t needle) {
    g_trap_code = 0;
    uint64_t count = 0;
    for (size_t i = 0; i < data_len; i++) {
        if (data_ptr[i] == needle) { count++; }
    }
    return count;
}

double fastmath_dot(const double *xs_ptr, size_t xs_len, const double *ys_ptr, size_t ys_len) {
    g_trap_code = 0;
    size_t n = xs_len < ys_len ? xs_len : ys_len;
    double acc = 0.0;
    for (size_t i = 0; i < n; i++) { acc += xs_ptr[i] * ys_ptr[i]; }
    return acc;
}

void fastmath_scale_inplace(double *xs_ptr, size_t xs_len, double factor) {
    g_trap_code = 0;
    for (size_t i = 0; i < xs_len; i++) { xs_ptr[i] *= factor; }
}

int64_t fastmath_divmod(int64_t a, int64_t b, int64_t *rem) {
    if (b == 0) {
        g_trap_code = 1;
        snprintf(g_trap_msg, sizeof(g_trap_msg), "division by zero");
        *rem = 0;
        return 0;
    }
    g_trap_code = 0;
    *rem = a % b;
    return a / b;
}

int64_t fastmath_checked_div(int64_t a, int64_t b) {
    if (b == 0) {
        g_trap_code = 2;
        snprintf(g_trap_msg, sizeof(g_trap_msg), "division by zero");
        return 0;
    }
    g_trap_code = 0;
    return a / b;
}
"""

MOCK_TINY_H = """#ifndef TINY_BLOOD_H
#define TINY_BLOOD_H
#include <stddef.h>
#include <stdint.h>
#define TINY_MAGIC 42u
#ifdef __cplusplus
extern "C" {
#endif
extern int32_t tiny_add(int32_t a, int32_t b);
extern uint64_t tiny_sum_bytes(const uint8_t *data_ptr, size_t data_len);
extern int32_t tiny_thread_enter(void);
extern void tiny_thread_leave(void);
extern int32_t tiny_last_trap_code(void);
extern const char *tiny_last_trap_msg(void);
extern int32_t tiny_cdylib_last_trap(void);
#ifdef __cplusplus
}
#endif
#endif
"""

MOCK_TINY_C = """#include "tiny_blood.h"
static int32_t g_trap = 0;
int32_t tiny_thread_enter(void) { return 0; }
void tiny_thread_leave(void) {}
int32_t tiny_last_trap_code(void) { return g_trap; }
const char *tiny_last_trap_msg(void) { return ""; }
int32_t tiny_cdylib_last_trap(void) { return g_trap != 0; }
int32_t tiny_add(int32_t a, int32_t b) { g_trap = 0; return a + b; }
uint64_t tiny_sum_bytes(const uint8_t *data_ptr, size_t data_len) {
    g_trap = 0;
    uint64_t s = 0;
    for (size_t i = 0; i < data_len; i++) { s += data_ptr[i]; }
    return s;
}
"""


class TestLiveAbi3Extension(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.cc = find_host_compiler()
        except CompileError:
            cls.cc = None

    def test_compile_and_import_abi3_311(self) -> None:
        if self.cc is None:
            self.skipTest("no host C compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            hdr_path = work / "fastmath_blood.h"
            mock_c = work / "mock_fastmath.c"
            shim_c = work / "_fastmath_py.c"
            hdr_path.write_text(MOCK_FASTMATH_H, encoding="utf-8")
            mock_c.write_text(MOCK_FASTMATH_C, encoding="utf-8")

            hdr = parse_header(hdr_path)
            shim = generate_c_shim(
                header=hdr,
                header_include="fastmath_blood.h",
                extension_stem="_fastmath",
                import_name="_fastmath",
                symbol_prefix="fastmath_",
            )
            self.assertEqual(shim.abi3_version, (3, 11))
            shim_c.write_text(shim.source, encoding="utf-8")
            (work / "_fastmath.pyi").write_text(
                generate_pyi_stub(hdr, symbol_prefix="fastmath_"), encoding="utf-8"
            )

            res = link_python_extension(
                shim_c=shim_c,
                header_dir=work,
                output_dir=work,
                extension_stem="_fastmath",
                extra_c_sources=(mock_c,),
                build_dir=work / "obj",
                compiler=self.cc,
            )
            self.assertTrue(res.extension_path.is_file())

            script = "\n".join(
                [
                    "import array, sys",
                    f"sys.path.insert(0, {str(work)!r})",
                    "import _fastmath as fm",
                    "assert fm.FASTMATH_VERSION_CODE == 1",
                    "assert fm.add(20, 22) == 42",
                    "assert fm.count_byte(b'abracadabra', ord('a')) == 5",
                    "assert fm.count_byte('abracadabra', ord('a')) == 5",
                    "a = array.array('d', [1.0, 2.0, 3.0])",
                    "b = array.array('d', [4.0, 5.0, 6.0])",
                    "assert fm.dot(a, b) == 32.0",
                    "fm.scale_inplace(a, 2.5)",
                    "assert list(a) == [2.5, 5.0, 7.5]",
                    "try:",
                    "    fm.dot(array.array('i', [1, 2]), b)",
                    "    raise AssertionError('expected TypeError')",
                    "except TypeError:",
                    "    pass",
                    "assert fm.divmod(17, 5) == (3, 2)",
                    "try:",
                    "    fm.checked_div(10, 0)",
                    "    raise AssertionError('expected BloodTrapError')",
                    "except fm.BloodTrapError as exc:",
                    "    assert isinstance(exc, RuntimeError)",
                    "    assert '2' in str(exc) and 'division by zero' in str(exc)",
                    "print('OK')",
                ]
            )
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
            self.assertEqual(proc.stdout.strip(), "OK")

    def test_compile_and_import_abi3_310(self) -> None:
        if self.cc is None:
            self.skipTest("no host C compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            hdr_path = work / "tiny_blood.h"
            mock_c = work / "mock_tiny.c"
            shim_c = work / "_tiny_py.c"
            hdr_path.write_text(MOCK_TINY_H, encoding="utf-8")
            mock_c.write_text(MOCK_TINY_C, encoding="utf-8")

            hdr = parse_header(hdr_path)
            shim = generate_c_shim(
                header=hdr,
                header_include="tiny_blood.h",
                extension_stem="_tiny",
                import_name="_tiny",
                symbol_prefix="tiny_",
            )
            self.assertEqual(shim.abi3_version, (3, 10))
            shim_c.write_text(shim.source, encoding="utf-8")

            link_python_extension(
                shim_c=shim_c,
                header_dir=work,
                output_dir=work,
                extension_stem="_tiny",
                extra_c_sources=(mock_c,),
                build_dir=work / "obj",
                compiler=self.cc,
            )
            script = (
                f"import sys; sys.path.insert(0, {str(work)!r}); "
                "import _tiny as t; "
                "assert t.TINY_MAGIC == 42; "
                "assert t.add(10, 32) == 42; "
                "assert t.sum_bytes(b'ABC') == 198; "
                "assert t.sum_bytes('ABC') == 198; "
                "assert t.sum_bytes(bytearray(b'\\x01\\x02\\x03')) == 6; "
                "print('OK')"
            )
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
            self.assertEqual(proc.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main()
