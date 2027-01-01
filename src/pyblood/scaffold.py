"""Project scaffolder for `pyblood init`."""

from __future__ import annotations

import re
from pathlib import Path

from pyblood.ci_template import render_cibuildwheel_workflow

_VALID_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def _render_pyproject(name: str, min_python: str) -> str:
    return "\n".join(
        [
            "[build-system]",
            'requires = ["pyblood>=0.1.0"]',
            'build-backend = "pyblood"',
            "",
            "[project]",
            f'name = "{name}"',
            'version = "0.1.0"',
            f'description = "Native Blood extension {name}"',
            f'requires-python = ">={min_python}"',
            "",
            "[tool.pyblood]",
            f'module-name = "{name}"',
            f'extension-name = "_{name}"',
            f'rt-prefix = "{name}"',
            f'symbol-prefix = "{name}_"',
            'python-source = "python"',
            'blood-package = "."',
            f'min-python = "{min_python}"',
            "release-gil = true",
            "",
        ]
    )


def _render_package_blood(name: str) -> str:
    return "\n".join(
        [
            "Package {",
            f'    name: "{name}"',
            '    version: "0.1.0"',
            "    caps: []",
            "    ffi: Ffi {",
            f'        symbols: ["{name}_*"]',
            "    }",
            "}",
            "",
        ]
    )


def _render_lib_blood(name: str) -> str:
    const_name = f"{name.upper()}_VERSION_CODE"
    return "\n".join(
        [
            f"namespace {name};",
            "",
            f'@export("{const_name}")',
            "pub const VERSION_CODE: u32 = 1u32",
            "",
            f'@export("{name}_add")',
            "pub fn add(a: i64, b: i64) -> i64 {",
            "    a + b",
            "}",
            "",
            f'@export("{name}_dot")',
            "pub fn dot(xs: [f64], ys: [f64]) -> f64 {",
            "    let n: u64 = if xs.len() < ys.len() { xs.len() } else { ys.len() }",
            "    loop (i: u64 = 0u64, acc: f64 = 0.0) {",
            "        if i >= n { break acc }",
            "        continue(i + 1u64, acc + xs[i] * ys[i])",
            "    }",
            "}",
            "",
        ]
    )


def _render_init_py(name: str) -> str:
    return "\n".join(
        [
            f'"""Python bindings for the {name} Blood extension."""',
            "",
            "from __future__ import annotations",
            "",
            "import os",
            "import sys",
            "from pathlib import Path",
            "",
            "if sys.platform == 'win32':",
            "    _pkg_dir = Path(__file__).resolve().parent",
            "    if _pkg_dir.is_dir():",
            "        os.add_dll_directory(str(_pkg_dir))",
            "",
            f"from . import _{name} as _native",
            f"from ._{name} import *",
            "",
            "__all__ = [name for name in dir(_native) if not name.startswith('_')]",
            "",
        ]
    )


def _render_gitignore() -> str:
    return "\n".join(
        [
            "__pycache__/",
            "build/",
            "dist/",
            "*.pyd",
            "*.so",
            "*.dll",
            "*.lib",
            "*.a",
            ".blood/",
            "",
        ]
    )


def scaffold_project(
    name: str,
    target_dir: Path | str | None = None,
    min_python: str = "3.11",
    with_ci: bool = False,
) -> Path:
    """Create a starter PyBlood extension project directory."""
    if not _VALID_NAME_RE.match(name):
        raise ValueError(
            f"invalid project name {name!r}; start with an ASCII letter and use [A-Za-z0-9_]"
        )
    if min_python not in ("3.10", "3.11", "3.12", "3.13"):
        raise ValueError(f"unsupported min-python {min_python!r}; expected 3.10-3.13")

    root = Path(target_dir or name).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"target directory is not empty: {root}")

    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "python" / name).mkdir(parents=True, exist_ok=True)

    (root / "pyproject.toml").write_text(_render_pyproject(name, min_python), encoding="utf-8")
    (root / "package.blood").write_text(_render_package_blood(name), encoding="utf-8")
    (root / "src" / "lib.blood").write_text(_render_lib_blood(name), encoding="utf-8")
    (root / "python" / name / "__init__.py").write_text(_render_init_py(name), encoding="utf-8")
    (root / ".gitignore").write_text(_render_gitignore(), encoding="utf-8")
    if with_ci:
        wf_dir = root / ".github" / "workflows"
        wf_dir.mkdir(parents=True, exist_ok=True)
        (wf_dir / "wheels.yml").write_text(
            render_cibuildwheel_workflow(name, min_python=min_python),
            encoding="utf-8",
        )
    return root
