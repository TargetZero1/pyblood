"""Cycle 4 (v0.4.0) tests: AArch64 Clang floor, CI template, blood-py, and bench."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pyblood.cli import main
from pyblood.compiler import CompileError, find_host_compiler
from pyblood.doctor import check_aarch64_clang_floor, parse_clang_version

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV040Features(unittest.TestCase):
    def test_parse_clang_version_and_aarch64_floor(self) -> None:
        apple_old = "Apple clang version 16.0.0 (clang-1600.0.26.3)\nTarget: arm64-apple-darwin24"
        apple_new = "Apple clang version 17.0.0 (clang-1700.0.13.3)\nTarget: arm64-apple-darwin24"
        gnu_old = "Debian clang version 17.0.6\nTarget: aarch64-unknown-linux-gnu"
        gnu_new = "Ubuntu clang version 18.1.3\nTarget: aarch64-unknown-linux-gnu"

        self.assertEqual(parse_clang_version(apple_old), (True, (16, 0)))
        self.assertEqual(parse_clang_version(apple_new), (True, (17, 0)))
        self.assertEqual(parse_clang_version(gnu_old), (False, (17, 0)))
        self.assertEqual(parse_clang_version(gnu_new), (False, (18, 1)))
        self.assertIsNone(parse_clang_version("gcc 13.2.0"))

        self.assertIsNone(check_aarch64_clang_floor("win32", "AMD64", gnu_old))
        self.assertIsNone(check_aarch64_clang_floor("win32", "ARM64", gnu_old))
        self.assertIsNone(check_aarch64_clang_floor("linux", "x86_64", gnu_old))

        r_lin_old = check_aarch64_clang_floor("linux", "aarch64", gnu_old)
        self.assertIsNotNone(r_lin_old)
        self.assertEqual(r_lin_old.status, "warn")  # type: ignore[union-attr]
        self.assertIn("clang-19", r_lin_old.hint)  # type: ignore[union-attr]

        r_lin_new = check_aarch64_clang_floor("linux", "aarch64", gnu_new)
        self.assertIsNotNone(r_lin_new)
        self.assertEqual(r_lin_new.status, "ok")  # type: ignore[union-attr]

        r_mac_old = check_aarch64_clang_floor("darwin", "arm64", apple_old)
        self.assertIsNotNone(r_mac_old)
        self.assertEqual(r_mac_old.status, "warn")  # type: ignore[union-attr]

        r_mac_new = check_aarch64_clang_floor("darwin", "arm64", apple_new)
        self.assertIsNotNone(r_mac_new)
        self.assertEqual(r_mac_new.status, "ok")  # type: ignore[union-attr]

    def test_init_with_ci_and_ci_template_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "vecops"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["init", "vecops", "--dir", str(dest), "--with-ci"])
            self.assertEqual(rc, 0)
            wf = dest / ".github" / "workflows" / "wheels.yml"
            self.assertTrue(wf.is_file())
            wf_text = wf.read_text(encoding="utf-8")
            self.assertIn("TargetZero1/bloodup@v1", wf_text)
            self.assertIn("pypa/cibuildwheel@v2", wf_text)
            self.assertIn("BLOOD_NO_RELR=1 BLOOD_CPU=generic", wf_text)
            self.assertIn("MACOSX_DEPLOYMENT_TARGET=14.4", wf_text)
            self.assertIn("pyblood audit", wf_text)
            self.assertIn("vecops-wheels-", wf_text)

            out_yaml = Path(tmp) / "custom.yml"
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(
                    [
                        "ci-template",
                        "--name",
                        "fastft",
                        "--min-python",
                        "3.13",
                        "--free-threaded",
                        "--out",
                        str(out_yaml),
                    ]
                )
            self.assertEqual(rc2, 0)
            custom = out_yaml.read_text(encoding="utf-8")
            self.assertIn("cpython-freethreading", custom)
            self.assertIn("cp313-*", custom)

        ref_tpl = REPO_ROOT / "templates" / "cibuildwheel-bloodup.yml"
        self.assertTrue(ref_tpl.is_file())
        self.assertFalse((REPO_ROOT / ".github" / "workflows").exists())

    def test_blood_py_helper_package_present(self) -> None:
        pkg = REPO_ROOT / "packages" / "blood-py"
        manifest = (pkg / "package.blood").read_text(encoding="utf-8")
        lib = (pkg / "src" / "lib.blood").read_text(encoding="utf-8")
        readme = (pkg / "README.md").read_text(encoding="utf-8")
        self.assertIn('name: "blood_py"', manifest)
        self.assertIn("namespace blood_py;", lib)
        self.assertIn("pub const ERR_NOT_FOUND: i32 = 1i32", lib)
        self.assertIn("pub fn err_code_name(code: i32) -> str", lib)
        self.assertIn("blood_py", readme)

    def test_bench_script_quick_json(self) -> None:
        try:
            find_host_compiler()
        except CompileError:
            self.skipTest("no host C compiler available")
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "bench.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "docs" / "bench.py"),
                    "--quick",
                    "--runs",
                    "1",
                    "--json",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
            data = json.loads(out_json.read_text(encoding="utf-8"))
            names = {row["benchmark"] for row in data["results"]}
            self.assertIn("dot", names)
            self.assertIn("scale_inplace", names)
            self.assertIn("count_byte", names)
            self.assertIn("greet_sink_str", names)
            self.assertIn("counter_100_adds", names)


if __name__ == "__main__":
    unittest.main()
