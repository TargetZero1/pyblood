"""Milestone v1.0.0 tests: CLI --version, wheel metadata/install integrity, and PyPI docs."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from pyblood import __version__
from pyblood._self_build import build_wheel as self_build_wheel
from pyblood.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestV100Release(unittest.TestCase):
    def test_cli_version_flag(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(buf.getvalue().strip(), f"pyblood {__version__}")

    def test_self_wheel_metadata_integrity_and_clean_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            install = Path(tmp) / "site"
            whl_name = self_build_wheel(str(out))
            self.assertEqual(whl_name, f"pyblood-{__version__}-py3-none-any.whl")
            whl_path = out / whl_name
            dist_info = f"pyblood-{__version__}.dist-info"

            with zipfile.ZipFile(whl_path) as zf:
                names = set(zf.namelist())
                for req in (
                    f"{dist_info}/METADATA",
                    f"{dist_info}/WHEEL",
                    f"{dist_info}/RECORD",
                    f"{dist_info}/LICENSE",
                    f"{dist_info}/entry_points.txt",
                    "pyblood/__init__.py",
                    "pyblood/cli.py",
                ):
                    self.assertIn(req, names)

                meta = zf.read(f"{dist_info}/METADATA").decode("utf-8")
                self.assertIn("Metadata-Version: 2.1", meta)
                self.assertIn("Name: pyblood", meta)
                self.assertIn(f"Version: {__version__}", meta)
                self.assertIn("Requires-Python: >=3.10", meta)
                self.assertIn("License: MIT", meta)
                self.assertIn("Project-URL: Repository,", meta)

                wheel_txt = zf.read(f"{dist_info}/WHEEL").decode("utf-8")
                self.assertIn("Root-Is-Purelib: true", wheel_txt)
                self.assertIn("Tag: py3-none-any", wheel_txt)

                ep = zf.read(f"{dist_info}/entry_points.txt").decode("utf-8")
                self.assertIn("pyblood = pyblood.cli:main", ep)

                record = zf.read(f"{dist_info}/RECORD").decode("utf-8")
                for line in record.splitlines():
                    arc, digest, size_str = line.split(",")
                    if not digest:
                        self.assertEqual(arc, f"{dist_info}/RECORD")
                        continue
                    data = zf.read(arc)
                    expected = "sha256=" + base64.urlsafe_b64encode(
                        hashlib.sha256(data).digest()
                    ).rstrip(b"=").decode("ascii")
                    self.assertEqual(digest, expected)
                    self.assertEqual(int(size_str), len(data))

                zf.extractall(install)

            check = (
                f"import sys; sys.path = [{str(install)!r}] + "
                f"[p for p in sys.path if 'pyblood' not in p.lower()]; "
                f"import pyblood; assert pyblood.__version__ == {__version__!r}; "
                "print('IMPORT_OK')"
            )
            proc = subprocess.run(
                [sys.executable, "-c", check],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"{proc.stdout}\n{proc.stderr}")
            self.assertEqual(proc.stdout.strip(), "IMPORT_OK")

    def test_pypi_checklist_exists_and_clean(self) -> None:
        pypi_doc = (REPO_ROOT / "docs" / "PYPI.md").read_text(encoding="utf-8")
        self.assertIn("twine check", pypi_doc)
        self.assertIn("testpypi", pypi_doc)
        self.assertIn("SHA256SUMS.txt", pypi_doc)
        self.assertNotIn("\u2014", pypi_doc)


if __name__ == "__main__":
    unittest.main()
