"""Minimal self-contained PEP 517/660 backend for PyBlood itself."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[import-not-found]

from pyblood.wheel import build_sdist_archive, build_wheel_archive, format_metadata

_PURE_TAG = "py3-none-any"


def _load_self_meta(root: Path) -> tuple[dict[str, Any], str]:
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    readme_file = project.get("readme")
    readme_text = (
        (root / readme_file).read_text(encoding="utf-8")
        if isinstance(readme_file, str) and (root / readme_file).is_file()
        else ""
    )
    authors: list[str] = []
    for entry in project.get("authors", []):
        if isinstance(entry, dict) and isinstance(entry.get("name"), str):
            authors.append(entry["name"])
    urls = tuple((str(k), str(v)) for k, v in project.get("urls", {}).items())
    lic = project.get("license")
    lic_text = lic.get("text", "") if isinstance(lic, dict) else str(lic or "")
    metadata = format_metadata(
        name=project["name"],
        version=project["version"],
        summary=project.get("description", ""),
        requires_python=project.get("requires-python", ">=3.10"),
        license_text=lic_text,
        authors=tuple(authors),
        requires_dist=tuple(project.get("dependencies", [])),
        readme_text=readme_text,
        project_urls=urls,
        classifiers=tuple(project.get("classifiers", [])),
        keywords=tuple(project.get("keywords", [])),
    )
    return project, metadata


def _collect_pkg_files(root: Path) -> dict[str, bytes]:
    src_pkg = root / "src" / "pyblood"
    files: dict[str, bytes] = {}
    for path in sorted(src_pkg.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root / "src").as_posix()
        files[rel] = path.read_bytes()
    return files


def _entry_points(project: dict[str, Any]) -> str | None:
    scripts = project.get("scripts")
    if not isinstance(scripts, dict) or not scripts:
        return None
    lines = ["[console_scripts]"]
    for name, target in sorted(scripts.items()):
        lines.append(f"{name} = {target}")
    lines.append("")
    return "\n".join(lines)


def get_requires_for_build_wheel(config_settings: dict[str, Any] | None = None) -> list[str]:
    del config_settings
    return []


def get_requires_for_build_sdist(config_settings: dict[str, Any] | None = None) -> list[str]:
    del config_settings
    return []


def get_requires_for_build_editable(config_settings: dict[str, Any] | None = None) -> list[str]:
    del config_settings
    return []


def prepare_metadata_for_build_wheel(
    metadata_directory: str,
    config_settings: dict[str, Any] | None = None,
) -> str:
    del config_settings
    root = Path.cwd()
    project, metadata = _load_self_meta(root)
    dist_info = f"{project['name'].replace('-', '_')}-{project['version']}.dist-info"
    dest = Path(metadata_directory) / dist_info
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "METADATA").write_text(metadata, encoding="utf-8")
    return dist_info


def build_wheel(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del config_settings, metadata_directory
    root = Path.cwd()
    project, metadata = _load_self_meta(root)
    lic_path = root / "LICENSE"
    wheel_path = build_wheel_archive(
        out_dir=Path(wheel_directory),
        dist_name=project["name"],
        version=project["version"],
        tag=_PURE_TAG,
        metadata_text=metadata,
        files=_collect_pkg_files(root),
        root_is_purelib=True,
        license_bytes=lic_path.read_bytes() if lic_path.is_file() else None,
        entry_points_text=_entry_points(project),
    )
    return wheel_path.name


def build_editable(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del config_settings, metadata_directory
    root = Path.cwd()
    project, metadata = _load_self_meta(root)
    files = {"pyblood.pth": f"{(root / 'src').resolve()}\n".encode()}
    wheel_path = build_wheel_archive(
        out_dir=Path(wheel_directory),
        dist_name=project["name"],
        version=project["version"],
        tag=_PURE_TAG,
        metadata_text=metadata,
        files=files,
        root_is_purelib=True,
        entry_points_text=_entry_points(project),
    )
    return wheel_path.name


def build_sdist(
    sdist_directory: str,
    config_settings: dict[str, Any] | None = None,
) -> str:
    del config_settings
    root = Path.cwd()
    project, metadata = _load_self_meta(root)
    sdist_path = build_sdist_archive(
        project_dir=root,
        out_dir=Path(sdist_directory),
        dist_name=project["name"],
        version=project["version"],
        metadata_text=metadata,
    )
    return sdist_path.name


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build PyBlood wheel and sdist locally")
    parser.add_argument("--out-dir", default="dist", help="Output directory")
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir).resolve()
    whl = build_wheel(str(out_dir))
    sdist = build_sdist(str(out_dir))
    print(f"built {out_dir / whl}")
    print(f"built {out_dir / sdist}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
