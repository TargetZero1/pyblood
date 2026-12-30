"""Tests for PyBlood configuration loading and validation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pyblood.config import ConfigError, load_config, normalize_dist_name, validate_rt_prefix


class TestConfig(unittest.TestCase):
    def test_validate_rt_prefix_accepts_valid(self) -> None:
        for pfx in ("blood", "fastmath", "a", "Ext_2_v1", "A" + "b" * 31):
            validate_rt_prefix(pfx)

    def test_validate_rt_prefix_rejects_invalid(self) -> None:
        for bad in ("", "1abc", "_abc", "abc_", "bad-name", "a" * 33, "foo.bar"):
            with self.assertRaises(ConfigError):
                validate_rt_prefix(bad)

    def test_normalize_dist_name(self) -> None:
        self.assertEqual(normalize_dist_name("My-Blood.Pkg__1"), "my_blood_pkg_1")

    def test_load_config_defaults_and_wrapper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "python" / "demo_ext").mkdir(parents=True)
            (root / "python" / "demo_ext" / "__init__.py").write_text("", encoding="utf-8")
            (root / "pyproject.toml").write_text(
                "\n".join(
                    [
                        "[project]",
                        'name = "demo-ext"',
                        'version = "0.2.0"',
                        'description = "Demo"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            cfg = load_config(root)
            self.assertEqual(cfg.module_name, "demo_ext")
            self.assertEqual(cfg.extension_name, "_demo_ext")
            self.assertEqual(cfg.import_name, "demo_ext._demo_ext")
            self.assertTrue(cfg.has_wrapper_package)
            self.assertEqual(cfg.rt_prefix, "demo_ext")
            self.assertEqual(cfg.min_python, (3, 10))
            self.assertTrue(cfg.release_gil)

    def test_load_config_rejects_python_39(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                "\n".join(
                    [
                        "[project]",
                        'name = "old"',
                        'version = "0.1.0"',
                        "[tool.pyblood]",
                        'min-python = "3.9"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_config(root)


if __name__ == "__main__":
    unittest.main()
