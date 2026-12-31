"""Project configuration loading and validation for PyBlood."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[import-not-found]


_RT_PREFIX_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
_DIST_NORM_RE = re.compile(r"[-_.]+")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(ValueError):
    """Raised when pyproject.toml or PyBlood configuration is invalid."""


@dataclass(frozen=True)
class ErrorMappingConfig:
    """Configuration for mapping Blood fails/err_out codes to Python exceptions."""

    base_name: str = "BloodError"
    message_fn: str | None = None
    codes: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True)
class ClassConfig:
    """Explicit handle-class binding configuration for std.hot-backed objects."""

    name: str
    prefix: str
    handle_type: str = "uint64_t"


@dataclass(frozen=True)
class PyBloodConfig:
    """Normalized configuration loaded from pyproject.toml."""

    project_dir: Path
    project_name: str
    version: str
    summary: str
    license_text: str
    requires_python: str
    readme: str | None
    authors: tuple[str, ...]
    module_name: str
    extension_name: str
    blood_package: str
    blood_target: str | None
    rt_prefix: str
    symbol_prefix: str
    python_source: Path | None
    min_python: tuple[int, int]
    release_gil: bool
    native_cpu: bool
    blood_cpu: str | None = None
    free_threaded: bool = False
    auto_classes: bool = True
    errors: ErrorMappingConfig = field(default_factory=ErrorMappingConfig)
    classes: tuple[ClassConfig, ...] = field(default_factory=tuple)
    extra_cflags: tuple[str, ...] = field(default_factory=tuple)
    extra_ldflags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def has_wrapper_package(self) -> bool:
        """Return True when a Python wrapper package exists under python_source."""
        if self.python_source is None:
            return False
        pkg_dir = self.python_source / self.module_name
        return (pkg_dir / "__init__.py").is_file()

    @property
    def import_name(self) -> str:
        """Return the fully qualified Python import name of the native module."""
        if self.has_wrapper_package and self.extension_name != self.module_name:
            return f"{self.module_name}.{self.extension_name}"
        return self.extension_name

    @property
    def extension_stem(self) -> str:
        """Return the leaf module name used for PyInit_<stem> and filenames."""
        return self.extension_name


def normalize_dist_name(name: str) -> str:
    """Normalize a distribution name for PEP 427 wheel/sdist filenames."""
    return _DIST_NORM_RE.sub("_", name).lower()


def validate_rt_prefix(prefix: str) -> None:
    """Validate a Blood --rt-prefix value against compiler rt_prefix_ok rules."""
    if not prefix:
        raise ConfigError("rt-prefix must not be empty")
    if prefix.endswith("_"):
        raise ConfigError(f"rt-prefix {prefix!r} must not end with '_'")
    if not _RT_PREFIX_RE.match(prefix):
        raise ConfigError(
            f"rt-prefix {prefix!r} must start with an ASCII letter, contain only "
            "ASCII letters, digits, or '_', and be at most 32 characters"
        )


def _parse_min_python(raw: Any) -> tuple[int, int]:
    if raw is None:
        return (3, 10)
    if not isinstance(raw, str):
        raise ConfigError("tool.pyblood.min-python must be a string like '3.10' or '3.11'")
    parts = raw.strip().split(".")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise ConfigError(f"invalid min-python version {raw!r}; expected '3.10' or '3.11'")
    major, minor = int(parts[0]), int(parts[1])
    if (major, minor) < (3, 10):
        raise ConfigError(f"PyBlood requires Python >= 3.10, got {raw!r}")
    return (major, minor)


def _validate_module_ident(name: str, field_name: str) -> str:
    if not _IDENT_RE.match(name):
        raise ConfigError(f"{field_name} {name!r} is not a valid C/Python identifier")
    return name


def _as_str_tuple(raw: Any, field_name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ConfigError(f"{field_name} must be a list of strings")
    return tuple(raw)


def _parse_errors_config(raw: Any) -> ErrorMappingConfig:
    if raw is None:
        return ErrorMappingConfig()
    if not isinstance(raw, dict):
        raise ConfigError("[tool.pyblood.errors] must be a table")
    base_name = _validate_module_ident(
        str(raw.get("base-name") or "BloodError"),
        "tool.pyblood.errors.base-name",
    )
    msg_raw = raw.get("message-fn")
    message_fn = str(msg_raw).strip() if isinstance(msg_raw, str) and msg_raw.strip() else None
    codes_raw = raw.get("codes")
    codes: list[tuple[int, str]] = []
    if codes_raw is not None:
        if not isinstance(codes_raw, dict):
            raise ConfigError("[tool.pyblood.errors.codes] must be a table")
        for key, val in codes_raw.items():
            try:
                code_int = int(str(key), 0)
            except ValueError as exc:
                raise ConfigError(
                    f"tool.pyblood.errors.codes key {key!r} must be an integer"
                ) from exc
            if not isinstance(val, str) or not val.strip():
                raise ConfigError(f"tool.pyblood.errors.codes[{key!r}] must be a class name string")
            cls_name = _validate_module_ident(val.strip(), f"tool.pyblood.errors.codes[{key!r}]")
            codes.append((code_int, cls_name))
        codes.sort(key=lambda item: item[0])
    return ErrorMappingConfig(base_name=base_name, message_fn=message_fn, codes=tuple(codes))


def _parse_classes_config(raw: Any) -> tuple[ClassConfig, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise ConfigError("[tool.pyblood.classes] must be a table")
    out: list[ClassConfig] = []
    for cls_name, entry in sorted(raw.items()):
        _validate_module_ident(str(cls_name), f"tool.pyblood.classes.{cls_name}")
        if not isinstance(entry, dict):
            raise ConfigError(f"[tool.pyblood.classes.{cls_name}] must be a table")
        prefix = entry.get("prefix")
        if not isinstance(prefix, str) or not prefix.strip():
            raise ConfigError(f"tool.pyblood.classes.{cls_name}.prefix is required")
        handle_type = str(entry.get("handle-type") or "uint64_t").strip()
        out.append(ClassConfig(name=str(cls_name), prefix=prefix.strip(), handle_type=handle_type))
    return tuple(out)


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"missing pyproject.toml at {path}") from exc
    except Exception as exc:
        raise ConfigError(f"failed to parse {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"unexpected TOML root in {path}")
    return data


def load_config(project_dir: Path | str | None = None) -> PyBloodConfig:
    """Load PyBlood configuration from pyproject.toml in project_dir."""
    root = Path(project_dir or ".").resolve()
    data = _read_toml(root / "pyproject.toml")

    project = data.get("project")
    if not isinstance(project, dict):
        raise ConfigError("pyproject.toml is missing a [project] table")

    project_name = project.get("name")
    version = project.get("version")
    if not isinstance(project_name, str) or not project_name.strip():
        raise ConfigError("[project].name is required")
    if not isinstance(version, str) or not version.strip():
        raise ConfigError("[project].version is required")

    summary = str(project.get("description") or "")
    requires_python = str(project.get("requires-python") or ">=3.10")

    lic = project.get("license")
    if isinstance(lic, dict):
        license_text = str(lic.get("text") or lic.get("file") or "")
    elif isinstance(lic, str):
        license_text = lic
    else:
        license_text = ""

    readme_raw = project.get("readme")
    if isinstance(readme_raw, str):
        readme: str | None = readme_raw
    elif isinstance(readme_raw, dict) and isinstance(readme_raw.get("file"), str):
        readme = readme_raw["file"]
    else:
        readme = None

    authors_raw = project.get("authors")
    authors: list[str] = []
    if isinstance(authors_raw, list):
        for entry in authors_raw:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                email = entry.get("email")
                if isinstance(email, str) and email.strip():
                    authors.append(f"{entry['name']} <{email}>")
                else:
                    authors.append(entry["name"])

    tool = data.get("tool")
    pyblood_tbl = tool.get("pyblood") if isinstance(tool, dict) else None
    if pyblood_tbl is None:
        pyblood_tbl = {}
    if not isinstance(pyblood_tbl, dict):
        raise ConfigError("[tool.pyblood] must be a table")

    default_mod = normalize_dist_name(project_name)
    module_name = _validate_module_ident(
        str(pyblood_tbl.get("module-name") or default_mod),
        "tool.pyblood.module-name",
    )

    py_src_raw = pyblood_tbl.get("python-source")
    python_source: Path | None
    if isinstance(py_src_raw, str) and py_src_raw.strip():
        python_source = (root / py_src_raw).resolve()
    elif (root / "python").is_dir():
        python_source = (root / "python").resolve()
    elif (root / "src").is_dir() and (root / "src" / module_name / "__init__.py").is_file():
        python_source = (root / "src").resolve()
    else:
        python_source = None

    ext_raw = pyblood_tbl.get("extension-name")
    if isinstance(ext_raw, str) and ext_raw.strip():
        extension_name = _validate_module_ident(ext_raw.strip(), "tool.pyblood.extension-name")
    elif python_source is not None and (python_source / module_name / "__init__.py").is_file():
        extension_name = f"_{module_name}"
    else:
        extension_name = module_name

    rt_prefix_raw = pyblood_tbl.get("rt-prefix")
    rt_prefix = str(rt_prefix_raw) if rt_prefix_raw is not None else module_name.rstrip("_")
    validate_rt_prefix(rt_prefix)

    symbol_prefix = str(pyblood_tbl.get("symbol-prefix") or "")
    blood_package = str(pyblood_tbl.get("blood-package") or ".")
    blood_target_raw = pyblood_tbl.get("blood-target")
    blood_target = str(blood_target_raw) if isinstance(blood_target_raw, str) else None

    min_python = _parse_min_python(pyblood_tbl.get("min-python"))
    release_gil = bool(pyblood_tbl.get("release-gil", True))
    native_cpu = bool(pyblood_tbl.get("native-cpu", False))
    blood_cpu_raw = pyblood_tbl.get("blood-cpu")
    blood_cpu = (
        str(blood_cpu_raw).strip()
        if isinstance(blood_cpu_raw, str) and blood_cpu_raw.strip()
        else None
    )
    extra_cflags = _as_str_tuple(pyblood_tbl.get("cflags"), "tool.pyblood.cflags")
    extra_ldflags = _as_str_tuple(pyblood_tbl.get("ldflags"), "tool.pyblood.ldflags")
    free_threaded = bool(pyblood_tbl.get("free-threaded", False))
    auto_classes = bool(pyblood_tbl.get("auto-classes", True))
    errors = _parse_errors_config(pyblood_tbl.get("errors"))
    classes = _parse_classes_config(pyblood_tbl.get("classes"))

    return PyBloodConfig(
        project_dir=root,
        project_name=project_name.strip(),
        version=version.strip(),
        summary=summary,
        license_text=license_text,
        requires_python=requires_python,
        readme=readme,
        authors=tuple(authors),
        module_name=module_name,
        extension_name=extension_name,
        blood_package=blood_package,
        blood_target=blood_target,
        rt_prefix=rt_prefix,
        symbol_prefix=symbol_prefix,
        python_source=python_source,
        min_python=min_python,
        release_gil=release_gil,
        native_cpu=native_cpu,
        blood_cpu=blood_cpu,
        free_threaded=free_threaded,
        auto_classes=auto_classes,
        errors=errors,
        classes=classes,
        extra_cflags=extra_cflags,
        extra_ldflags=extra_ldflags,
    )
