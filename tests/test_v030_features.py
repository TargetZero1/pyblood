"""Cycle 3 (v0.3.0) tests: v0.0.29 headers, sinks, error classes, std.hot classes, free-threading."""

from __future__ import annotations

import ast
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from pyblood.audit import audit_wheel
from pyblood.backend import build_wheel
from pyblood.codegen_c import generate_c_shim
from pyblood.codegen_pyi import generate_pyi_stub
from pyblood.compiler import CompileError, find_host_compiler
from pyblood.config import ErrorMappingConfig, load_config
from pyblood.header import parse_header_text
from pyblood.wheel import compute_wheel_tag

V029_ALIGN_HEADER = """#ifndef V29_BLOOD_H
#define V29_BLOOD_H
#ifndef blood_alignas_defined
#define blood_alignas_defined
#if defined(_MSC_VER)
#define BLOOD_ALIGNAS(n) __declspec(align(n))
#else
#define BLOOD_ALIGNAS(n) _Alignas(n)
#endif
#endif
#ifndef blood_align_defined
#define blood_align_defined
#define BLOOD_ALIGN(n)
#endif
#include <stdint.h>
#define V29_FLAG 1u
typedef struct BLOOD_ALIGN(16) {
    BLOOD_ALIGNAS(16) float x;
    float y;
} AlignedVec;
extern int32_t v29_ping(void);
extern int32_t v29_thread_enter(void);
extern void v29_thread_leave(void);
extern int32_t v29_last_trap_code(void);
extern const char *v29_last_trap_msg(void);
extern int32_t v29_cdylib_last_trap(void);
#endif
"""

SINK_EDGE_HEADER = """#ifndef EDGE_BLOOD_H
#define EDGE_BLOOD_H
#include <stddef.h>
#include <stdint.h>
extern void edge_raw_bytes(void (*cb)(const uint8_t *, size_t, void *), void *ctx);
extern void edge_char_str(void (*emit)(const char *, size_t, void *), void *ctx);
extern void edge_two_sinks(void (*a_str)(const uint8_t *, size_t, void *), void *ctx_a, void (*b_str)(const uint8_t *, size_t, void *), void *ctx_b);
extern void edge_two_errs(int32_t *err_code, int32_t *out_err);
extern const char *edge_err_msg(int32_t code);
extern int32_t edge_thread_enter(void);
extern void edge_thread_leave(void);
extern int32_t edge_last_trap_code(void);
extern const char *edge_last_trap_msg(void);
extern int32_t edge_cdylib_last_trap(void);
#endif
"""

LIVE_V030_H = """#ifndef DEMO_BLOOD_H
#define DEMO_BLOOD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
extern void demo_greet(const char *name, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx);
extern void demo_encode_chunks(int32_t repeats, void (*out_bytes)(const uint8_t *ptr, size_t len, void *ctx), void *ctx);
extern int64_t demo_lookup(int64_t key, int32_t *err_code);
extern const char *demo_err_msg(int32_t code);
extern uint64_t demo_counter_new(int64_t start);
extern void demo_counter_drop(uint64_t handle);
extern void demo_counter_add(uint64_t handle, int64_t delta);
extern int64_t demo_counter_get(uint64_t handle);
extern void demo_counter_label(uint64_t handle, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx);
extern int64_t demo_counter_live_count(void);
extern int32_t demo_thread_enter(void);
extern void demo_thread_leave(void);
extern int32_t demo_last_trap_code(void);
extern const char *demo_last_trap_msg(void);
extern int32_t demo_cdylib_last_trap(void);
#ifdef __cplusplus
}
#endif
#endif
"""

LIVE_V030_C = """#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#if defined(_WIN32)
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
static int32_t g_trap = 0;
static int64_t g_slots[16];
static int g_used[16];
static int64_t g_live = 0;
EXPORT int32_t demo_thread_enter(void) { return 0; }
EXPORT void demo_thread_leave(void) {}
EXPORT int32_t demo_last_trap_code(void) { return g_trap; }
EXPORT const char *demo_last_trap_msg(void) { return g_trap ? "trap" : ""; }
EXPORT int32_t demo_cdylib_last_trap(void) { return g_trap != 0; }
EXPORT void demo_greet(const char *name, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx) {
    g_trap = 0;
    const char *prefix = "hello, ";
    out_str((const uint8_t *)prefix, strlen(prefix), ctx);
    out_str((const uint8_t *)name, strlen(name), ctx);
}
EXPORT void demo_encode_chunks(int32_t repeats, void (*out_bytes)(const uint8_t *ptr, size_t len, void *ctx), void *ctx) {
    g_trap = 0;
    const uint8_t chunk[32] = {
        0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,
        16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    };
    for (int32_t i = 0; i < repeats; i++) {
        out_bytes(chunk, sizeof(chunk), ctx);
    }
}
EXPORT const char *demo_err_msg(int32_t code) {
    if (code == 1) { return "key not found"; }
    if (code == 2) { return "negative key invalid"; }
    return "unknown error";
}
EXPORT int64_t demo_lookup(int64_t key, int32_t *err_code) {
    g_trap = 0;
    if (key == 0) { *err_code = 1; return 0; }
    if (key < 0) { *err_code = 2; return 0; }
    *err_code = 0;
    return key * 100;
}
EXPORT uint64_t demo_counter_new(int64_t start) {
    g_trap = 0;
    for (int i = 0; i < 16; i++) {
        if (!g_used[i]) {
            g_used[i] = 1;
            g_slots[i] = start;
            g_live++;
            return (uint64_t)(i + 1);
        }
    }
    g_trap = 1;
    return 0;
}
EXPORT void demo_counter_drop(uint64_t handle) {
    if (handle >= 1 && handle <= 16) {
        int i = (int)(handle - 1);
        if (g_used[i]) {
            g_used[i] = 0;
            g_live--;
        }
    }
}
EXPORT void demo_counter_add(uint64_t handle, int64_t delta) {
    g_trap = 0;
    if (handle >= 1 && handle <= 16 && g_used[handle - 1]) {
        g_slots[handle - 1] += delta;
    }
}
EXPORT int64_t demo_counter_get(uint64_t handle) {
    g_trap = 0;
    if (handle >= 1 && handle <= 16 && g_used[handle - 1]) {
        return g_slots[handle - 1];
    }
    return 0;
}
EXPORT void demo_counter_label(uint64_t handle, void (*out_str)(const uint8_t *ptr, size_t len, void *ctx), void *ctx) {
    g_trap = 0;
    char buf[64];
    int n = snprintf(buf, sizeof(buf), "counter=%lld", (long long)demo_counter_get(handle));
    if (n > 0) {
        out_str((const uint8_t *)buf, (size_t)n, ctx);
    }
}
EXPORT int64_t demo_counter_live_count(void) {
    g_trap = 0;
    return g_live;
}
"""


class TestV030Features(unittest.TestCase):
    def test_blood_v029_alignas_macros_and_structs(self) -> None:
        hdr = parse_header_text(V029_ALIGN_HEADER)
        const_names = {c.name for c in hdr.consts}
        self.assertEqual(const_names, {"V29_FLAG"})
        self.assertEqual(len(hdr.structs), 1)
        vec = hdr.structs[0]
        self.assertEqual(vec.name, "AlignedVec")
        self.assertEqual([(f.c_type, f.name) for f in vec.fields], [("float", "x"), ("float", "y")])
        self.assertEqual([fn.name for fn in hdr.supported_functions], ["v29_ping"])

    def test_free_threaded_codegen_and_wheel_tags(self) -> None:
        hdr = parse_header_text(V029_ALIGN_HEADER)
        shim = generate_c_shim(hdr, "v29_blood.h", "_v29", free_threaded=True)
        self.assertIn("#ifndef Py_GIL_DISABLED", shim.source)
        self.assertIn("#define Py_LIMITED_API 0x030A0000", shim.source)
        self.assertIn("{Py_mod_gil, Py_MOD_GIL_NOT_USED}", shim.source)

        self.assertEqual(
            compute_wheel_tag(
                (3, 10), platform_name="win32", machine="AMD64", free_threaded_abi="cp313t"
            ),
            "cp313-cp313t-win_amd64",
        )
        self.assertEqual(
            compute_wheel_tag(
                (3, 10), platform_name="linux", machine="x86_64", free_threaded_abi="cp313t"
            ),
            "cp313-cp313t-manylinux_2_28_x86_64",
        )

    def test_sink_edge_cases_and_message_fn_exclusion(self) -> None:
        hdr = parse_header_text(SINK_EDGE_HEADER)
        by_name = {fn.name: fn for fn in hdr.functions}
        self.assertTrue(by_name["edge_raw_bytes"].supported)
        self.assertEqual(by_name["edge_raw_bytes"].sink_param.kind, "sink_bytes")  # type: ignore[union-attr]
        self.assertTrue(by_name["edge_char_str"].supported)
        self.assertEqual(by_name["edge_char_str"].sink_param.kind, "sink_str")  # type: ignore[union-attr]
        self.assertFalse(by_name["edge_two_sinks"].supported)
        self.assertFalse(by_name["edge_two_errs"].supported)
        self.assertFalse(by_name["edge_err_msg"].supported)

        errs = ErrorMappingConfig(
            base_name="EdgeError", message_fn="edge_err_msg", codes=((1, "EdgeNotFound"),)
        )
        shim = generate_c_shim(hdr, "edge_blood.h", "_edge", symbol_prefix="edge_", errors=errs)
        self.assertIn("pyblood_sink_write_char", shim.source)
        self.assertIn("edge_err_msg", shim.source)
        exported_py = {py for _, py in shim.exported_names}
        self.assertNotIn("err_msg", exported_py)
        stub = generate_pyi_stub(hdr, symbol_prefix="edge_", errors=errs)
        self.assertIn("def raw_bytes() -> bytes: ...", stub)
        self.assertIn("def char_str() -> str: ...", stub)
        ast.parse(stub)

    def test_config_errors_and_classes_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                "\n".join(
                    [
                        "[project]",
                        'name = "demo"',
                        'version = "0.3.0"',
                        "[tool.pyblood]",
                        'rt-prefix = "demo"',
                        "free-threaded = true",
                        "auto-classes = false",
                        "[tool.pyblood.errors]",
                        'base-name = "DemoError"',
                        'message-fn = "demo_err_msg"',
                        "[tool.pyblood.errors.codes]",
                        '"1" = "NotFoundError"',
                        '"2" = "InvalidInputError"',
                        "[tool.pyblood.classes.Counter]",
                        'prefix = "demo_counter"',
                        'handle-type = "uint64_t"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            cfg = load_config(root)
            self.assertTrue(cfg.free_threaded)
            self.assertFalse(cfg.auto_classes)
            self.assertEqual(cfg.errors.base_name, "DemoError")
            self.assertEqual(cfg.errors.message_fn, "demo_err_msg")
            self.assertEqual(cfg.errors.codes, ((1, "NotFoundError"), (2, "InvalidInputError")))
            self.assertEqual(len(cfg.classes), 1)
            self.assertEqual(cfg.classes[0].name, "Counter")
            self.assertEqual(cfg.classes[0].prefix, "demo_counter")

    def test_live_sink_errors_and_hot_classes(self) -> None:
        try:
            cc = find_host_compiler()
        except CompileError:
            self.skipTest("no host C compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "v030_proj"
            fake_bin = Path(tmp) / "fake_bin"
            wheel_dir = Path(tmp) / "wheels"
            unpack_dir = Path(tmp) / "unpacked"
            fake_bin.mkdir()
            (root / "src").mkdir(parents=True)
            (root / "python" / "demo").mkdir(parents=True)

            (root / "pyproject.toml").write_text(
                "\n".join(
                    [
                        "[project]",
                        'name = "demo"',
                        'version = "0.3.0"',
                        'description = "v0.3.0 live E2E"',
                        "[tool.pyblood]",
                        'module-name = "demo"',
                        'extension-name = "_demo"',
                        'rt-prefix = "demo"',
                        'symbol-prefix = "demo_"',
                        'python-source = "python"',
                        'blood-package = "."',
                        'min-python = "3.10"',
                        "[tool.pyblood.errors]",
                        'base-name = "BloodError"',
                        'message-fn = "demo_err_msg"',
                        "[tool.pyblood.errors.codes]",
                        '"1" = "NotFoundError"',
                        '"2" = "InvalidInputError"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            (root / "package.blood").write_text(
                'Package { name: "demo" version: "0.3.0" caps: [] }\n', encoding="utf-8"
            )
            (root / "src" / "lib.blood").write_text("namespace demo;\n", encoding="utf-8")
            (root / "python" / "demo" / "__init__.py").write_text(
                "\n".join(
                    [
                        "import os, sys",
                        "from pathlib import Path",
                        "if sys.platform == 'win32':",
                        "    os.add_dll_directory(str(Path(__file__).resolve().parent))",
                        "from ._demo import *",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            driver_py = fake_bin / "fake_blood.py"
            driver_py.write_text(
                f"""import subprocess, sys
from pathlib import Path
args = sys.argv[1:]
hdr = Path(args[args.index("--emit-header") + 1])
out = Path(args[args.index("-o") + 1])
hdr.parent.mkdir(parents=True, exist_ok=True)
hdr.write_text({LIVE_V030_H!r}, encoding="utf-8")
c_src = hdr.parent / "demo_blood.c"
c_src.write_text({LIVE_V030_C!r}, encoding="utf-8")
if {cc.kind!r} == "msvc":
    implib = out.with_suffix(".lib")
    cmd = [{cc.executable!r}, "/nologo", "/O2", "/MD", "/LD", str(c_src), f"/I{{hdr.parent}}", f"/Fo:{{hdr.parent / 'demo_blood.obj'}}", f"/Fe:{{out}}", "/link", f"/IMPLIB:{{implib}}"]
else:
    cmd = [{cc.executable!r}, "-O2", "-shared", "-fPIC", str(c_src), f"-I{{hdr.parent}}", "-o", str(out)]
p = subprocess.run(cmd, capture_output=True, text=True)
if p.returncode != 0:
    print(p.stdout, p.stderr, file=sys.stderr)
    sys.exit(p.returncode)
""",
                encoding="utf-8",
            )
            if os.name == "nt":
                wrapper = fake_bin / "blood.cmd"
                wrapper.write_text(
                    f'@echo off\r\n"{sys.executable}" "{driver_py}" %*\r\n', encoding="utf-8"
                )
            else:
                wrapper = fake_bin / "blood"
                wrapper.write_text(
                    f'#!/bin/sh\nexec "{sys.executable}" "{driver_py}" "$@"\n', encoding="utf-8"
                )
                wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)

            patched_env = dict(cc.env)
            patched_env["PATH"] = f"{fake_bin}{os.pathsep}{patched_env.get('PATH', '')}"
            old_cwd = Path.cwd()
            with mock.patch.dict(os.environ, patched_env, clear=True):
                os.chdir(root)
                try:
                    whl_name = build_wheel(str(wheel_dir))
                    whl_path = wheel_dir / whl_name
                    rep = audit_wheel(whl_path)
                    self.assertTrue(rep.ok, msg=str(rep.to_dict()))
                finally:
                    os.chdir(old_cwd)

            with zipfile.ZipFile(whl_path) as zf:
                stub_text = zf.read("demo/_demo.pyi").decode("utf-8")
                ast.parse(stub_text)
                for expected in (
                    "class BloodError(Exception): ...",
                    "class NotFoundError(BloodError): ...",
                    "class InvalidInputError(BloodError): ...",
                    "class Counter:",
                    "def greet(name: str) -> str: ...",
                    "def encode_chunks(repeats: int) -> bytes: ...",
                    "def lookup(key: int) -> int: ...",
                ):
                    self.assertIn(expected, stub_text)
                zf.extractall(unpack_dir)

            script = "\n".join(
                [
                    "import gc, sys",
                    f"sys.path.insert(0, {str(unpack_dir)!r})",
                    "import demo",
                    "assert not hasattr(demo, 'err_msg')",
                    "assert demo.greet('world') == 'hello, world'",
                    "raw = demo.encode_chunks(5)",
                    "assert raw == bytes(range(32)) * 5",
                    "assert demo.lookup(3) == 300",
                    "assert issubclass(demo.NotFoundError, demo.BloodError)",
                    "assert issubclass(demo.InvalidInputError, demo.BloodError)",
                    "try:",
                    "    demo.lookup(0)",
                    "    raise AssertionError('expected NotFoundError')",
                    "except demo.NotFoundError as exc:",
                    "    assert 'not found' in str(exc) and 'code 1' in str(exc)",
                    "try:",
                    "    demo.lookup(-2)",
                    "    raise AssertionError('expected InvalidInputError')",
                    "except demo.InvalidInputError as exc:",
                    "    assert 'negative' in str(exc) and 'code 2' in str(exc)",
                    "assert demo.Counter.live_count() == 0",
                    "c = demo.Counter(10)",
                    "assert demo.Counter.live_count() == 1",
                    "assert c.get() == 10",
                    "c.add(5)",
                    "assert c.get() == 15",
                    "assert c.label() == 'counter=15'",
                    "del c",
                    "gc.collect()",
                    "assert demo.Counter.live_count() == 0",
                    "with demo.Counter(7) as c2:",
                    "    assert demo.Counter.live_count() == 1",
                    "    assert c2.get() == 7",
                    "assert demo.Counter.live_count() == 0",
                    "c2.close()",
                    "try:",
                    "    c2.get()",
                    "    raise AssertionError('expected ValueError on closed handle')",
                    "except ValueError:",
                    "    pass",
                    "print('V030_E2E_OK')",
                ]
            )
            proc = subprocess.run(
                [sys.executable, "-c", script], capture_output=True, text=True, check=False
            )
            self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
            self.assertEqual(proc.stdout.strip(), "V030_E2E_OK")


if __name__ == "__main__":
    unittest.main()
