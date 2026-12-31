"""PEP 517 and PEP 660 build backend implementation for PyBlood projects."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyblood.audit import audit_wheel
from pyblood.codegen_c import generate_c_shim
from pyblood.codegen_pyi import generate_pyi_stub
from pyblood.compiler import (
    BloodCoreArtifact,
    LinkResult,
    compile_blood_core,
    extension_filename,
    link_python_extension,
)
from pyblood.config import PyBloodConfig, load_config, normalize_dist_name
from pyblood.header import HeaderModule, parse_header
from pyblood.wheel import (
    build_sdist_archive,
    build_wheel_archive,
    compute_wheel_tag,
    format_metadata,
)


@dataclass(frozen=True)
class BuildOutputs:
    """Artifacts produced by a full Stage 1 -> Stage 2 -> Stage 3 build."""

    config: PyBloodConfig
    core: BloodCoreArtifact
    header: HeaderModule
    shim_c: Path
    stub_pyi: Path
    link: LinkResult
    abi3_version: tuple[int, int]
    skipped: bool = False


def compute_build_fingerprint(
    config: PyBloodConfig,
    release: bool,
    native_cpu: bool | None,
    no_relr: bool | None = None,
    blood_cpu: str | None = None,
) -> str:
    """Hash project manifests, Blood sources, and build knobs for incremental develop."""
    hasher = hashlib.sha256()
    hasher.update(
        json.dumps(
            {
                "module": config.module_name,
                "ext": config.extension_stem,
                "rt_prefix": config.rt_prefix,
                "symbol_prefix": config.symbol_prefix,
                "min_python": list(config.min_python),
                "release_gil": config.release_gil,
                "release": release,
                "native_cpu": config.native_cpu if native_cpu is None else native_cpu,
                "no_relr": no_relr,
                "blood_cpu": blood_cpu or config.blood_cpu,
                "free_threaded": config.free_threaded,
                "auto_classes": config.auto_classes,
                "errors": [
                    config.errors.base_name,
                    config.errors.message_fn,
                    list(config.errors.codes),
                ],
                "classes": [[c.name, c.prefix, c.handle_type] for c in config.classes],
                "cflags": list(config.extra_cflags),
                "ldflags": list(config.extra_ldflags),
            },
            sort_keys=True,
        ).encode("utf-8")
    )
    pkg_root = (config.project_dir / config.blood_package).resolve()
    candidates: list[Path] = [config.project_dir / "pyproject.toml"]
    if pkg_root.is_dir():
        candidates.extend(sorted(pkg_root.rglob("*.blood")))
    for path in candidates:
        if "build" in path.parts or ".git" in path.parts or not path.is_file():
            continue
        rel = path.relative_to(config.project_dir).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def _try_load_cached_outputs(
    config: PyBloodConfig,
    output_dir: Path,
    work_dir: Path,
    fingerprint: str,
) -> BuildOutputs | None:
    state_path = work_dir / ".build-state.json"
    if not state_path.is_file():
        return None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if state.get("fingerprint") != fingerprint:
        return None
    ext_path = output_dir / extension_filename(config.extension_stem)
    stub_pyi = output_dir / f"{config.extension_stem}.pyi"
    header_path = Path(state.get("header_path", ""))
    core_path = Path(state.get("core_path", ""))
    shim_c = Path(state.get("shim_c", ""))
    if not (
        ext_path.is_file() and stub_pyi.is_file() and header_path.is_file() and shim_c.is_file()
    ):
        return None
    dll_raw = state.get("companion_dll")
    companion_dll = Path(dll_raw) if dll_raw else None
    if companion_dll is not None and not companion_dll.is_file():
        return None
    abi3_raw = state.get("abi3_version", [3, 10])
    return BuildOutputs(
        config=config,
        core=BloodCoreArtifact(
            header_path=header_path,
            core_path=core_path,
            import_lib=Path(state["import_lib"]) if state.get("import_lib") else None,
            runtime_dll=Path(state["runtime_dll"]) if state.get("runtime_dll") else None,
            emit_kind=str(state.get("emit_kind", "cdylib")),
        ),
        header=parse_header(header_path),
        shim_c=shim_c,
        stub_pyi=stub_pyi,
        link=LinkResult(
            extension_path=ext_path,
            companion_dll=companion_dll,
            compiler_kind=str(state.get("compiler_kind", "cached")),
        ),
        abi3_version=(int(abi3_raw[0]), int(abi3_raw[1])),
        skipped=True,
    )


def _save_build_state(work_dir: Path, fingerprint: str, outputs: BuildOutputs) -> None:
    state = {
        "fingerprint": fingerprint,
        "header_path": str(outputs.core.header_path),
        "core_path": str(outputs.core.core_path),
        "import_lib": str(outputs.core.import_lib) if outputs.core.import_lib else None,
        "runtime_dll": str(outputs.core.runtime_dll) if outputs.core.runtime_dll else None,
        "emit_kind": outputs.core.emit_kind,
        "shim_c": str(outputs.shim_c),
        "companion_dll": str(outputs.link.companion_dll) if outputs.link.companion_dll else None,
        "compiler_kind": outputs.link.compiler_kind,
        "abi3_version": list(outputs.abi3_version),
    }
    (work_dir / ".build-state.json").write_text(json.dumps(state, indent=2), encoding="utf-8")


def _read_readme(config: PyBloodConfig) -> str:
    if not config.readme:
        return ""
    path = config.project_dir / config.readme
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _build_metadata_text(config: PyBloodConfig) -> str:
    return format_metadata(
        name=config.project_name,
        version=config.version,
        summary=config.summary,
        requires_python=config.requires_python,
        license_text=config.license_text,
        authors=config.authors,
        readme_text=_read_readme(config),
    )


def build_extension(
    config: PyBloodConfig,
    output_dir: Path,
    build_dir: Path | None = None,
    release: bool = True,
    native_cpu: bool | None = None,
    no_relr: bool | None = None,
    blood_cpu: str | None = None,
    incremental: bool = False,
    force: bool = False,
) -> BuildOutputs:
    """Run Stage 1 (Blood), Stage 2 (C11/.pyi codegen), and Stage 3 (host C link)."""
    work_dir = (build_dir or (config.project_dir / "build" / "pyblood")).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    fingerprint = compute_build_fingerprint(config, release, native_cpu, no_relr, blood_cpu)
    if incremental and not force:
        cached = _try_load_cached_outputs(config, output_dir, work_dir, fingerprint)
        if cached is not None:
            return cached

    core = compile_blood_core(
        config,
        work_dir,
        release=release,
        native_cpu=native_cpu,
        no_relr=no_relr,
        blood_cpu=blood_cpu,
    )
    header = parse_header(core.header_path)
    shim = generate_c_shim(
        header=header,
        header_include=core.header_path.name,
        extension_stem=config.extension_stem,
        import_name=config.import_name,
        symbol_prefix=config.symbol_prefix,
        min_python=config.min_python,
        release_gil=config.release_gil,
        errors=config.errors,
        classes=config.classes,
        auto_classes=config.auto_classes,
        free_threaded=config.free_threaded,
    )
    shim_c = work_dir / f"{config.extension_stem}_py.c"
    shim_c.write_text(shim.source, encoding="utf-8")

    stub_text = generate_pyi_stub(
        header,
        symbol_prefix=config.symbol_prefix,
        errors=config.errors,
        classes=config.classes,
        auto_classes=config.auto_classes,
    )
    stub_pyi = output_dir / f"{config.extension_stem}.pyi"
    output_dir.mkdir(parents=True, exist_ok=True)
    stub_pyi.write_text(stub_text, encoding="utf-8")

    core_lib = core.import_lib if core.import_lib is not None else core.core_path
    link = link_python_extension(
        shim_c=shim_c,
        header_dir=core.header_path.parent,
        output_dir=output_dir,
        extension_stem=config.extension_stem,
        core_lib=core_lib,
        runtime_dll=core.runtime_dll,
        project_root=config.project_dir,
        extra_cflags=config.extra_cflags,
        extra_ldflags=config.extra_ldflags,
        build_dir=work_dir,
    )
    outputs = BuildOutputs(
        config=config,
        core=core,
        header=header,
        shim_c=shim_c,
        stub_pyi=stub_pyi,
        link=link,
        abi3_version=shim.abi3_version,
        skipped=False,
    )
    _save_build_state(work_dir, fingerprint, outputs)
    return outputs


def _collect_python_files(config: PyBloodConfig) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    if config.python_source is None or not config.python_source.is_dir():
        return files
    pkg_dir = config.python_source / config.module_name
    if not pkg_dir.is_dir():
        return files
    for path in sorted(pkg_dir.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo", ".pyd", ".so", ".dll"):
            continue
        rel = path.relative_to(config.python_source).as_posix()
        files[rel] = path.read_bytes()
    return files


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
    config = load_config()
    norm = normalize_dist_name(config.project_name)
    dist_info = f"{norm}-{config.version}.dist-info"
    target = Path(metadata_directory) / dist_info
    target.mkdir(parents=True, exist_ok=True)
    (target / "METADATA").write_text(_build_metadata_text(config), encoding="utf-8")
    return dist_info


def prepare_metadata_for_build_editable(
    metadata_directory: str,
    config_settings: dict[str, Any] | None = None,
) -> str:
    return prepare_metadata_for_build_wheel(metadata_directory, config_settings)


def build_wheel(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del metadata_directory
    settings = config_settings or {}
    native_cpu = bool(settings.get("native_cpu")) if "native_cpu" in settings else None
    no_relr = bool(settings.get("no_relr")) if "no_relr" in settings else None
    blood_cpu = str(settings["blood_cpu"]) if settings.get("blood_cpu") else None
    config = load_config()
    stage_dir = config.project_dir / "build" / "pyblood" / "wheel_stage"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    outputs = build_extension(
        config,
        output_dir=stage_dir,
        release=True,
        native_cpu=native_cpu,
        no_relr=no_relr,
        blood_cpu=blood_cpu,
        force=True,
    )
    files = _collect_python_files(config)

    prefix = f"{config.module_name}/" if config.has_wrapper_package else ""
    files[f"{prefix}{outputs.link.extension_path.name}"] = outputs.link.extension_path.read_bytes()
    files[f"{prefix}{outputs.stub_pyi.name}"] = outputs.stub_pyi.read_bytes()
    if outputs.link.companion_dll is not None:
        files[f"{prefix}{outputs.link.companion_dll.name}"] = (
            outputs.link.companion_dll.read_bytes()
        )

    macho_path = (
        outputs.link.extension_path if outputs.link.extension_path.suffix == ".so" else None
    )
    tag = compute_wheel_tag(outputs.abi3_version, macho_path=macho_path)
    lic_path = config.project_dir / "LICENSE"
    lic_bytes = lic_path.read_bytes() if lic_path.is_file() else None
    wheel_path = build_wheel_archive(
        out_dir=Path(wheel_directory),
        dist_name=config.project_name,
        version=config.version,
        tag=tag,
        metadata_text=_build_metadata_text(config),
        files=files,
        root_is_purelib=False,
        license_bytes=lic_bytes,
    )
    report = audit_wheel(wheel_path)
    if not report.ok:
        errors = "; ".join(
            f"{f.code}: {f.message}" for f in report.findings if f.severity == "error"
        )
        raise RuntimeError(f"wheel audit failed for {wheel_path.name}: {errors}")
    return wheel_path.name


def build_editable(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    del metadata_directory
    settings = config_settings or {}
    native_cpu = bool(settings.get("native_cpu")) if "native_cpu" in settings else None
    config = load_config()
    dest_dir = (
        config.python_source / config.module_name
        if config.has_wrapper_package and config.python_source is not None
        else config.project_dir
    )
    outputs = build_extension(config, output_dir=dest_dir, release=False, native_cpu=native_cpu)
    pth_root = config.python_source if config.python_source is not None else config.project_dir
    files = {f"{normalize_dist_name(config.project_name)}.pth": f"{pth_root}\n".encode()}
    tag = compute_wheel_tag(outputs.abi3_version)
    wheel_path = build_wheel_archive(
        out_dir=Path(wheel_directory),
        dist_name=config.project_name,
        version=config.version,
        tag=tag,
        metadata_text=_build_metadata_text(config),
        files=files,
        root_is_purelib=False,
    )
    return wheel_path.name


def build_sdist(
    sdist_directory: str,
    config_settings: dict[str, Any] | None = None,
) -> str:
    del config_settings
    config = load_config()
    sdist_path = build_sdist_archive(
        project_dir=config.project_dir,
        out_dir=Path(sdist_directory),
        dist_name=config.project_name,
        version=config.version,
        metadata_text=_build_metadata_text(config),
    )
    return sdist_path.name
