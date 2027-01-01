"""Deterministic PEP 427 wheel, PEP 517 sdist, and Mach-O tag utilities."""

from __future__ import annotations

import base64
import hashlib
import io
import os
import platform
import struct
import sys
import sysconfig
import tarfile
import zipfile
from pathlib import Path

from pyblood.config import normalize_dist_name

MACOS_MIN_FLOOR = (14, 4)
_FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
_MH_MAGIC_64 = 0xFEEDFACF
_MH_CIGAM_64 = 0xCFFAEDFE
_FAT_MAGIC = 0xCAFEBABE
_FAT_CIGAM = 0xBEBAFECA
_LC_VERSION_MIN_MACOSX = 0x24
_LC_BUILD_VERSION = 0x32

_SDIST_SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".blood",
        "build",
        "dist",
        "release",
    }
)
_SDIST_SKIP_EXTS = frozenset({".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib", ".obj", ".o", ".a"})


def _read_single_macho_minos(data: bytes, base: int) -> tuple[int, int] | None:
    if len(data) - base < 32:
        return None
    magic = struct.unpack_from("<I", data, base)[0]
    if magic == _MH_MAGIC_64:
        endian = "<"
    elif magic == _MH_CIGAM_64:
        endian = ">"
    else:
        return None

    _, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from(f"{endian}IIIIIII", data, base + 4)
    offset = base + 32
    end = min(len(data), offset + sizeofcmds)
    for _ in range(ncmds):
        if offset + 8 > end:
            break
        cmd, cmdsize = struct.unpack_from(f"{endian}II", data, offset)
        if cmdsize < 8 or offset + cmdsize > len(data):
            break
        if cmd == _LC_BUILD_VERSION and cmdsize >= 16:
            # platform (u32), minos (u32), sdk (u32), ntools (u32)
            minos = struct.unpack_from(f"{endian}I", data, offset + 12)[0]
            return ((minos >> 16) & 0xFFFF, (minos >> 8) & 0xFF)
        if cmd == _LC_VERSION_MIN_MACOSX and cmdsize >= 16:
            version = struct.unpack_from(f"{endian}I", data, offset + 8)[0]
            return ((version >> 16) & 0xFFFF, (version >> 8) & 0xFF)
        offset += cmdsize
    return None


def read_macho_minos(path: Path | str) -> tuple[int, int] | None:
    """Read minimum macOS version from a 64-bit or fat/universal Mach-O binary."""
    data = Path(path).read_bytes()
    if len(data) < 8:
        return None
    magic_be = struct.unpack_from(">I", data, 0)[0]
    if magic_be in (_FAT_MAGIC, _FAT_CIGAM):
        endian = ">" if magic_be == _FAT_MAGIC else "<"
        nfat = struct.unpack_from(f"{endian}I", data, 4)[0]
        found: list[tuple[int, int]] = []
        for idx in range(nfat):
            entry_off = 8 + idx * 20
            if entry_off + 20 > len(data):
                break
            _, _, slice_offset, _, _ = struct.unpack_from(f"{endian}IIIII", data, entry_off)
            ver = _read_single_macho_minos(data, slice_offset)
            if ver is not None:
                found.append(ver)
        return max(found) if found else None
    return _read_single_macho_minos(data, 0)


def _platform_tag(
    platform_name: str | None = None,
    machine: str | None = None,
    macho_path: Path | None = None,
    manylinux_version: str = "2_28",
) -> str:
    os_name = (platform_name or sys.platform).lower()
    arch = (machine or platform.machine()).lower()
    if arch in ("amd64", "x86_64", "x64"):
        norm_arch = "x86_64"
    elif arch in ("arm64", "aarch64"):
        norm_arch = "arm64"
    else:
        norm_arch = arch

    if os_name.startswith("win"):
        if norm_arch == "x86_64":
            return "win_amd64"
        if norm_arch == "arm64":
            return "win_arm64"
        return f"win_{norm_arch}"

    if os_name == "darwin" or os_name.startswith("mac"):
        minos = read_macho_minos(macho_path) if macho_path is not None else None
        if minos is None or minos < MACOS_MIN_FLOOR:
            minos = MACOS_MIN_FLOOR
        return f"macosx_{minos[0]}_{minos[1]}_{norm_arch}"

    linux_arch = "aarch64" if norm_arch == "arm64" else norm_arch
    if manylinux_version:
        return f"manylinux_{manylinux_version}_{linux_arch}"
    return f"linux_{linux_arch}"


def compute_wheel_tag(
    abi3_version: tuple[int, int],
    platform_name: str | None = None,
    machine: str | None = None,
    macho_path: Path | None = None,
    manylinux_version: str = "2_28",
    free_threaded_abi: str | None = None,
) -> str:
    """Compute a PEP 425 abi3 or free-threaded wheel tag."""
    plat = _platform_tag(
        platform_name=platform_name,
        machine=machine,
        macho_path=macho_path,
        manylinux_version=manylinux_version,
    )
    if free_threaded_abi:
        py_tag = free_threaded_abi.rstrip("t")
        return f"{py_tag}-{free_threaded_abi}-{plat}"
    if sysconfig.get_config_var("Py_GIL_DISABLED") == 1:
        maj, min_v = sys.version_info[0], sys.version_info[1]
        return f"cp{maj}{min_v}-cp{maj}{min_v}t-{plat}"
    major, minor = abi3_version
    return f"cp{major}{minor}-abi3-{plat}"


def format_metadata(
    name: str,
    version: str,
    summary: str = "",
    requires_python: str = ">=3.10",
    license_text: str = "",
    authors: tuple[str, ...] = (),
    requires_dist: tuple[str, ...] = (),
    readme_text: str = "",
    readme_content_type: str = "text/markdown",
    project_urls: tuple[tuple[str, str], ...] = (),
    classifiers: tuple[str, ...] = (),
    keywords: tuple[str, ...] = (),
) -> str:
    """Render PEP 566 / Core Metadata 2.1 text."""
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {name}",
        f"Version: {version}",
    ]
    if summary:
        lines.append(f"Summary: {summary}")
    if authors:
        lines.append(f"Author: {', '.join(authors)}")
    if license_text:
        lines.append(f"License: {license_text}")
    if requires_python:
        lines.append(f"Requires-Python: {requires_python}")
    if keywords:
        lines.append(f"Keywords: {','.join(keywords)}")
    for cls in classifiers:
        lines.append(f"Classifier: {cls}")
    for label, url in project_urls:
        lines.append(f"Project-URL: {label}, {url}")
    for dep in requires_dist:
        lines.append(f"Requires-Dist: {dep}")
    if readme_text:
        lines.append(f"Description-Content-Type: {readme_content_type}")
        lines.append("")
        lines.append(readme_text.rstrip() + "\n")
    else:
        lines.append("")
    return "\n".join(lines)


def format_wheel_file(tag: str, root_is_purelib: bool, generator: str = "pyblood 1.0.0") -> str:
    """Render dist-info/WHEEL content."""
    pure = "true" if root_is_purelib else "false"
    return "\n".join(
        [
            "Wheel-Version: 1.0",
            f"Generator: {generator}",
            f"Root-Is-Purelib: {pure}",
            f"Tag: {tag}",
            "",
        ]
    )


def _record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    encoded = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"sha256={encoded}"


def _write_zip_entry(
    zf: zipfile.ZipFile, arcname: str, data: bytes, executable: bool = False
) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    mode = 0o100755 if executable else 0o100644
    info.external_attr = mode << 16
    zf.writestr(info, data)


def build_wheel_archive(
    out_dir: Path,
    dist_name: str,
    version: str,
    tag: str,
    metadata_text: str,
    files: dict[str, bytes],
    root_is_purelib: bool = False,
    license_bytes: bytes | None = None,
    entry_points_text: str | None = None,
) -> Path:
    """Build a deterministic PEP 427 wheel and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    norm_name = normalize_dist_name(dist_name)
    wheel_name = f"{norm_name}-{version}-{tag}.whl"
    wheel_path = out_dir / wheel_name
    dist_info = f"{norm_name}-{version}.dist-info"

    all_entries: dict[str, bytes] = dict(files)
    all_entries[f"{dist_info}/METADATA"] = metadata_text.encode("utf-8")
    all_entries[f"{dist_info}/WHEEL"] = format_wheel_file(tag, root_is_purelib).encode("utf-8")
    if license_bytes is not None:
        all_entries[f"{dist_info}/LICENSE"] = license_bytes
    if entry_points_text is not None:
        all_entries[f"{dist_info}/entry_points.txt"] = entry_points_text.encode("utf-8")

    record_lines: list[str] = []
    record_arcname = f"{dist_info}/RECORD"

    with zipfile.ZipFile(wheel_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname in sorted(all_entries):
            payload = all_entries[arcname]
            is_exec = arcname.endswith((".so", ".dylib", ".pyd", ".dll"))
            _write_zip_entry(zf, arcname, payload, executable=is_exec)
            record_lines.append(f"{arcname},{_record_digest(payload)},{len(payload)}")
        record_lines.append(f"{record_arcname},,")
        _write_zip_entry(zf, record_arcname, ("\n".join(record_lines) + "\n").encode("utf-8"))

    return wheel_path


def _should_skip_sdist_path(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in _SDIST_SKIP_DIRS or part.endswith(".egg-info"):
            return True
    return rel_path.suffix.lower() in _SDIST_SKIP_EXTS


def build_sdist_archive(
    project_dir: Path,
    out_dir: Path,
    dist_name: str,
    version: str,
    metadata_text: str,
) -> Path:
    """Build a deterministic PEP 517 source distribution (.tar.gz)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    norm_name = normalize_dist_name(dist_name)
    stem = f"{norm_name}-{version}"
    sdist_path = out_dir / f"{stem}.tar.gz"

    entries: list[tuple[str, bytes]] = [(f"{stem}/PKG-INFO", metadata_text.encode("utf-8"))]
    for root, dirs, filenames in os.walk(project_dir):
        dirs[:] = sorted(
            d for d in dirs if d not in _SDIST_SKIP_DIRS and not d.endswith(".egg-info")
        )
        for fname in sorted(filenames):
            full = Path(root) / fname
            rel = full.relative_to(project_dir)
            if _should_skip_sdist_path(rel):
                continue
            arcname = f"{stem}/{rel.as_posix()}"
            entries.append((arcname, full.read_bytes()))

    entries.sort(key=lambda item: item[0])
    with tarfile.open(sdist_path, mode="w:gz", format=tarfile.PAX_FORMAT) as tf:
        for arcname, payload in entries:
            info = tarfile.TarInfo(name=arcname)
            info.size = len(payload)
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mode = 0o755 if arcname.endswith(".sh") else 0o644
            tf.addfile(info, io.BytesIO(payload))

    return sdist_path
