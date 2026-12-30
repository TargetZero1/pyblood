"""CLI smoke tests for init, inspect-header, and doctor."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from pyblood.cli import main
from tests.test_header import SAMPLE_HEADER


class TestCli(unittest.TestCase):
    def test_init_scaffolds_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "my_ext"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["init", "my_ext", "--dir", str(dest)])
            self.assertEqual(rc, 0)
            self.assertTrue((dest / "pyproject.toml").is_file())
            self.assertTrue((dest / "package.blood").is_file())
            self.assertTrue((dest / "src" / "lib.blood").is_file())
            self.assertTrue((dest / "python" / "my_ext" / "__init__.py").is_file())

    def test_inspect_header_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hdr = Path(tmp) / "fastmath_blood.h"
            hdr.write_text(SAMPLE_HEADER, encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["inspect-header", str(hdr), "--symbol-prefix", "fastmath_", "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["rt_prefix"], "fastmath")
            self.assertEqual(data["py_limited_api"], "0x030B0000")
            names = {f["py_name"] for f in data["functions"] if f["supported"]}
            self.assertIn("add", names)
            self.assertIn("dot", names)

    def test_doctor_json(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["doctor", "--json"])
        self.assertIn(rc, (0, 1))
        items = json.loads(buf.getvalue())
        names = {item["name"] for item in items}
        self.assertIn("python", names)
        self.assertIn("python-headers", names)
        self.assertIn("blood", names)
        self.assertIn("c-compiler", names)


if __name__ == "__main__":
    unittest.main()
