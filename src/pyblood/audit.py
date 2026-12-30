"""Wheel integrity, Windows DLL sibling loader, and hygiene auditor."""

from __future__ import annotations

import base64
import hashlib
import os
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_LEAK_SUFFIXES = (".pdb", ".exp", ".implib", ".obj", ".o", ".ilk")
_TEXT_EXTS = (".py", ".pyi", ".txt", ".md", ".toml", ".cfg")


@dataclass(frozen=True)
class AuditFinding:
    """Single finding produced by auditing a built wheel."""

    severity: str  # "error" | "warn"
    code: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AuditReport:
    """Structured result of auditing a PyBlood wheel."""

    wheel_path: Path
    ok: bool
    is_windows_wheel: bool
    extensions: tuple[str, ...]
    companion_dlls: tuple[str, ...]
    findings: tuple[AuditFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "wheel_path": str(self.wheel_path),
            "ok": self.ok,
            "is_windows_wheel": self.is_windows_wheel,
            "extensions": list(self.extensions),
            "companion_dlls": list(self.companion_dlls),
            "findings": [f.to_dict() for f in self.findings],
        }


def _record_digest(data: bytes) -> str:
    digest = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _check_record(zf: zipfile.ZipFile, names: list[str], findings: list[AuditFinding]) -> None:
    record_names = [n for n in names if n.endswith(".dist-info/RECORD")]
    if len(record_names) != 1:
        findings.append(
            AuditFinding(
                "error", "record-missing", f"expected 1 RECORD file, found {len(record_names)}"
            )
        )
        return
    record_name = record_names[0]
    seen: set[str] = set()
    for line in zf.read(record_name).decode("utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split(",")
        if len(parts) != 3:
            findings.append(
                AuditFinding("error", "record-malformed", f"malformed RECORD line: {line}")
            )
            continue
        arc, digest, size_str = parts
        seen.add(arc)
        if arc not in names:
            findings.append(
                AuditFinding("error", "record-dangling", f"RECORD lists missing entry: {arc}")
            )
            continue
        if arc == record_name:
            continue
        payload = zf.read(arc)
        if size_str and int(size_str) != len(payload):
            findings.append(
                AuditFinding(
                    "error", "record-size", f"size mismatch for {arc}: {size_str} != {len(payload)}"
                )
            )
        expected = _record_digest(payload)
        if digest != expected:
            findings.append(AuditFinding("error", "record-hash", f"sha256 mismatch for {arc}"))
    for name in names:
        if name not in seen:
            findings.append(
                AuditFinding("error", "record-unlisted", f"entry missing from RECORD: {name}")
            )


def _check_windows_dll_layout(
    zf: zipfile.ZipFile,
    names: list[str],
    extensions: list[str],
    companion_dlls: list[str],
    findings: list[AuditFinding],
) -> None:
    for ext in extensions:
        if not ext.endswith(".pyd"):
            continue
        pkg_dir = ext.rsplit("/", 1)[0] if "/" in ext else ""
        if not companion_dlls:
            findings.append(
                AuditFinding(
                    "warn",
                    "windows-no-blood-dll",
                    f"{ext} has no bundled *_blood.dll (ok only for staticlib links)",
                )
            )
            continue
        local_dlls = [
            d for d in companion_dlls if (d.rsplit("/", 1)[0] if "/" in d else "") == pkg_dir
        ]
        if not local_dlls:
            findings.append(
                AuditFinding(
                    "error",
                    "windows-dll-misplaced",
                    f"{ext} has no sibling *_blood.dll in {pkg_dir or 'wheel root'}",
                )
            )
        if pkg_dir:
            init_name = f"{pkg_dir}/__init__.py"
            if init_name not in names:
                findings.append(
                    AuditFinding(
                        "warn",
                        "windows-missing-init",
                        f"missing {init_name} for os.add_dll_directory",
                    )
                )
            else:
                init_src = zf.read(init_name).decode("utf-8", errors="replace")
                if "add_dll_directory" not in init_src:
                    findings.append(
                        AuditFinding(
                            "warn",
                            "windows-missing-dll-loader",
                            f"{init_name} does not call os.add_dll_directory for sibling DLL loading",
                        )
                    )


def _check_privacy_leaks(
    zf: zipfile.ZipFile,
    names: list[str],
    forbidden_terms: tuple[str, ...],
    findings: list[AuditFinding],
) -> None:
    terms = [t for t in forbidden_terms if t and len(t) >= 4]
    if not terms:
        return
    for name in names:
        data = zf.read(name)
        is_license = name.endswith("/LICENSE")
        for term in terms:
            needle_a = term.encode("utf-8")
            needle_u16 = term.encode("utf-16le")
            if needle_a in data or needle_u16 in data:
                if is_license and (b"Copyright" in data):
                    continue
                if (
                    name.endswith(_TEXT_EXTS)
                    or name.endswith(".dist-info/METADATA")
                    or name.endswith((".pyd", ".so", ".dll"))
                ):
                    findings.append(
                        AuditFinding(
                            "error", "privacy-leak", f"found local identifier {term!r} in {name}"
                        )
                    )


def audit_wheel(
    wheel_path: Path | str,
    forbidden_terms: tuple[str, ...] = (),
) -> AuditReport:
    """Validate RECORD integrity, Windows sibling DLL layout, stray build files, and leaks."""
    path = Path(wheel_path).resolve()
    findings: list[AuditFinding] = []
    is_win = "-win_" in path.name.lower() or "_win_" in path.name.lower()
    extensions: list[str] = []
    companion_dlls: list[str] = []

    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        _check_record(zf, names, findings)

        for name in names:
            low = name.lower()
            if low.endswith(_LEAK_SUFFIXES) or (low.endswith(".lib") and not is_win):
                findings.append(
                    AuditFinding(
                        "error",
                        "stray-build-artifact",
                        f"unexpected build artifact in wheel: {name}",
                    )
                )
            if low.endswith((".pyd", ".abi3.so", ".so")):
                extensions.append(name)
            if low.endswith("_blood.dll"):
                companion_dlls.append(name)

        if is_win:
            _check_windows_dll_layout(zf, names, extensions, companion_dlls, findings)

        terms = forbidden_terms
        if not terms:
            user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
            if user:
                terms = (user,)
        _check_privacy_leaks(zf, names, terms, findings)

    ok = not any(f.severity == "error" for f in findings)
    return AuditReport(
        wheel_path=path,
        ok=ok,
        is_windows_wheel=is_win,
        extensions=tuple(extensions),
        companion_dlls=tuple(companion_dlls),
        findings=tuple(findings),
    )


def format_audit_report(report: AuditReport) -> str:
    """Format an AuditReport for terminal output."""
    status = "OK" if report.ok else "FAIL"
    lines = [f"[{status}] {report.wheel_path.name}"]
    lines.append(f"  extensions: {', '.join(report.extensions) or '(none)'}")
    if report.companion_dlls:
        lines.append(f"  companion_dlls: {', '.join(report.companion_dlls)}")
    for f in report.findings:
        lines.append(f"  [{f.severity.upper()}] {f.code}: {f.message}")
    return "\n".join(lines)
