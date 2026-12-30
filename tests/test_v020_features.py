"""Cycle 2 (v0.2.0) tests: audit, wheel env controls, fat Mach-O, bool validation, and E2E."""

from __future__ import annotations

import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from pyblood.audit import audit_wheel
from pyblood.backend import build_extension, build_wheel
from pyblood.codegen_c import generate_c_shim
from pyblood.compiler import CompileError, build_blood_command, find_host_compiler
from pyblood.config import load_config
from pyblood.header import parse_header_text
from pyblood.wheel import build_wheel_archive, format_metadata, read_macho_minos

BOOL_HEADER = """#ifndef BMOD_BLOOD_H
#define BMOD_BLOOD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
extern size_t bmod_flip_bools(bool *flags_ptr, size_t flags_len);
extern int32_t bmod_thread_enter(void);
extern void bmod_thread_leave(void);
extern int32_t bmod_last_trap_code(void);
extern const char *bmod_last_trap_msg(void);
extern int32_t bmod_cdylib_last_trap(void);
#ifdef __cplusplus
}
#endif
#endif
"""

E2E_BLOOD_H = """#ifndef DEMO_BLOOD_H
#define DEMO_BLOOD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define DEMO_VERSION 2u
#ifdef __cplusplus
extern "C" {
#endif
extern int64_t demo_add(int64_t a, int64_t b);
extern int64_t demo_div(int64_t a, int64_t b);
extern size_t demo_count_true(bool *flags_ptr, size_t flags_len);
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

E2E_BLOOD_C = """#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
static int32_t g_trap = 0;
EXPORT int32_t demo_thread_enter(void) { return 0; }
EXPORT void demo_thread_leave(void) {}
EXPORT int32_t demo_last_trap_code(void) { return g_trap; }
EXPORT const char *demo_last_trap_msg(void) { return g_trap ? "division by zero" : ""; }
EXPORT int32_t demo_cdylib_last_trap(void) { return g_trap != 0; }
EXPORT int64_t demo_add(int64_t a, int64_t b) { g_trap = 0; return a + b; }
EXPORT int64_t demo_div(int64_t a, int64_t b) {
    if (b == 0) { g_trap = 1; return 0; }
    g_trap = 0;
    return a / b;
}
EXPORT size_t demo_count_true(bool *flags_ptr, size_t flags_len) {
    g_trap = 0;
    size_t n = 0;
    for (size_t i = 0; i < flags_len; i++) {
        if (flags_ptr[i]) { n++; }
        flags_ptr[i] = !flags_ptr[i];
    }
    return n;
}
"""


def _macho_slice(cmd: int, minos_major: int, minos_minor: int) -> bytes:
    minos = (minos_major << 16) | (minos_minor << 8)
    lc = (
        struct.pack("<IIIIII", cmd, 24, 1, minos, minos, 0)
        if cmd == 0x32
        else struct.pack("<IIII", cmd, 16, minos, minos)
    )
    hdr = struct.pack("<IIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 1, len(lc), 0, 0)
    return hdr + lc


class TestV020Features(unittest.TestCase):
    def test_build_blood_command_env_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                '[project]\nname="demo"\nversion="0.1.0"\n[tool.pyblood]\nrt-prefix="demo"\n',
                encoding="utf-8",
            )
            cfg = load_config(root)
            build_dir = root / "build"

            cmd_l, env_l, art_l = build_blood_command(
                cfg, build_dir, os_name="linux", machine="x86_64", base_env={}
            )
            self.assertEqual(art_l.emit_kind, "staticlib")
            self.assertIn("--emit", cmd_l)
            self.assertEqual(env_l["BLOOD_NO_RELR"], "1")
            self.assertEqual(env_l["BLOOD_CPU"], "generic")

            _, env_nat, _ = build_blood_command(
                cfg, build_dir, native_cpu=True, os_name="linux", machine="x86_64", base_env={}
            )
            self.assertNotIn("BLOOD_NO_RELR", env_nat)
            self.assertNotIn("BLOOD_CPU", env_nat)

            _, env_ovr, _ = build_blood_command(
                cfg,
                build_dir,
                no_relr=True,
                blood_cpu="x86-64-v3",
                os_name="linux",
                machine="x86_64",
                base_env={},
            )
            self.assertEqual(env_ovr["BLOOD_NO_RELR"], "1")
            self.assertEqual(env_ovr["BLOOD_CPU"], "x86-64-v3")

            _, env_mac, art_mac = build_blood_command(
                cfg, build_dir, os_name="darwin", machine="arm64", base_env={}
            )
            self.assertEqual(art_mac.emit_kind, "staticlib")
            self.assertEqual(env_mac["MACOSX_DEPLOYMENT_TARGET"], "14.4")

            _, _, art_mac_x64 = build_blood_command(
                cfg, build_dir, os_name="darwin", machine="x86_64", base_env={}
            )
            self.assertEqual(art_mac_x64.emit_kind, "cdylib")

            _, _, art_win = build_blood_command(
                cfg, build_dir, os_name="win32", machine="AMD64", base_env={}
            )
            self.assertEqual(art_win.emit_kind, "cdylib")
            self.assertIsNotNone(art_win.import_lib)
            self.assertIsNotNone(art_win.runtime_dll)

    def test_fat_macho_and_version_min_reader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            s1 = _macho_slice(0x24, 13, 5)
            s2 = _macho_slice(0x32, 15, 1)
            fat_hdr = struct.pack(">II", 0xCAFEBABE, 2)
            off1 = 8 + 40
            off2 = off1 + len(s1)
            arch1 = struct.pack(">IIIII", 0x01000007, 3, off1, len(s1), 0)
            arch2 = struct.pack(">IIIII", 0x0100000C, 0, off2, len(s2), 0)
            fat_path = Path(tmp) / "universal.so"
            fat_path.write_bytes(fat_hdr + arch1 + arch2 + s1 + s2)
            self.assertEqual(read_macho_minos(fat_path), (15, 1))

    def test_bool_slice_codegen_emits_validation(self) -> None:
        hdr = parse_header_text(BOOL_HEADER)
        shim = generate_c_shim(hdr, "bmod_blood.h", "_bmod", symbol_prefix="bmod_")
        self.assertEqual(shim.abi3_version, (3, 11))
        self.assertIn("pyblood_check_bool_slice", shim.source)
        self.assertIn("bool buffer element must be 0 or 1", shim.source)

    def test_audit_wheel_detects_missing_loader_and_stray_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            meta = format_metadata("demo", "0.2.0")
            whl_ok = build_wheel_archive(
                out,
                "demo",
                "0.2.0",
                "cp311-abi3-win_amd64",
                meta,
                {
                    "demo/__init__.py": b"import os\nos.add_dll_directory('.')\n",
                    "demo/_demo.pyd": b"MZ",
                    "demo/demo_blood.dll": b"MZ",
                },
            )
            rep_ok = audit_wheel(whl_ok, forbidden_terms=("__never_present__",))
            self.assertTrue(rep_ok.ok)
            self.assertEqual(rep_ok.findings, ())

            whl_bad = build_wheel_archive(
                out / "bad",
                "demo",
                "0.2.0",
                "cp311-abi3-win_amd64",
                meta,
                {
                    "demo/__init__.py": b"pass\n",
                    "demo/_demo.pyd": b"MZ",
                    "demo/demo_blood.dll": b"MZ",
                    "demo/debug.pdb": b"PDB",
                },
            )
            rep_bad = audit_wheel(whl_bad, forbidden_terms=("__never_present__",))
            self.assertFalse(rep_bad.ok)
            codes = {f.code for f in rep_bad.findings}
            self.assertIn("stray-build-artifact", codes)
            self.assertIn("windows-missing-dll-loader", codes)

    def test_e2e_fake_blood_wheel_audit_import_and_incremental_develop(self) -> None:
        try:
            cc = find_host_compiler()
        except CompileError:
            self.skipTest("no host C compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo_proj"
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
                        'version = "0.2.0"',
                        'description = "Demo E2E"',
                        "[tool.pyblood]",
                        'module-name = "demo"',
                        'extension-name = "_demo"',
                        'rt-prefix = "demo"',
                        'symbol-prefix = "demo_"',
                        'python-source = "python"',
                        'blood-package = "."',
                        'min-python = "3.11"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            (root / "package.blood").write_text(
                'Package { name: "demo" version: "0.2.0" caps: [] }\n', encoding="utf-8"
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

            # Create fake blood CLI that compiles a real Blood-style DLL + import lib.
            driver_py = fake_bin / "fake_blood.py"
            driver_py.write_text(
                f"""import subprocess, sys
from pathlib import Path
args = sys.argv[1:]
hdr = Path(args[args.index("--emit-header") + 1])
out = Path(args[args.index("-o") + 1])
hdr.parent.mkdir(parents=True, exist_ok=True)
hdr.write_text({E2E_BLOOD_H!r}, encoding="utf-8")
c_src = hdr.parent / "demo_blood.c"
c_src.write_text({E2E_BLOOD_C!r}, encoding="utf-8")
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

            # Build wheel with fake blood on PATH + MSVC env active.
            patched_env = dict(cc.env)
            patched_env["PATH"] = f"{fake_bin}{os.pathsep}{patched_env.get('PATH', '')}"
            old_cwd = Path.cwd()
            with mock.patch.dict(os.environ, patched_env, clear=True):
                os.chdir(root)
                try:
                    whl_name = build_wheel(str(wheel_dir))
                    whl_path = wheel_dir / whl_name
                    self.assertTrue(whl_path.is_file())
                    rep = audit_wheel(whl_path)
                    self.assertTrue(rep.ok, msg=str(rep.to_dict()))

                    # Unpack wheel into clean directory and import in fresh subprocess.
                    with zipfile.ZipFile(whl_path) as zf:
                        zf.extractall(unpack_dir)
                    script = "\n".join(
                        [
                            "import sys, ctypes",
                            f"sys.path.insert(0, {str(unpack_dir)!r})",
                            "import demo",
                            "assert demo.DEMO_VERSION == 2",
                            "assert demo.add(19, 23) == 42",
                            "flags = (ctypes.c_ubyte * 4)(1, 0, 1, 1)",
                            "mv = memoryview(flags).cast('B').cast('?')",
                            "assert demo.count_true(mv) == 3",
                            "assert list(bytes(flags)) == [0, 1, 0, 0]",
                            "bad = (ctypes.c_ubyte * 2)(0, 2)",
                            "try:",
                            "    demo.count_true(memoryview(bad).cast('B').cast('?'))",
                            "    raise AssertionError('expected ValueError for bool byte 2')",
                            "except ValueError:",
                            "    pass",
                            "try:",
                            "    demo.div(10, 0)",
                            "    raise AssertionError('expected BloodTrapError')",
                            "except demo.BloodTrapError as exc:",
                            "    assert 'division by zero' in str(exc)",
                            "print('E2E_OK')",
                        ]
                    )
                    proc = subprocess.run(
                        [sys.executable, "-c", script], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
                    self.assertEqual(proc.stdout.strip(), "E2E_OK")

                    # Verify incremental develop hits cache on second run.
                    cfg = load_config(root)
                    dest = root / "python" / "demo"
                    out1 = build_extension(cfg, dest, release=False, incremental=True)
                    self.assertFalse(out1.skipped)
                    out2 = build_extension(cfg, dest, release=False, incremental=True)
                    self.assertTrue(out2.skipped)
                    out3 = build_extension(cfg, dest, release=False, incremental=True, force=True)
                    self.assertFalse(out3.skipped)
                finally:
                    os.chdir(old_cwd)
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
