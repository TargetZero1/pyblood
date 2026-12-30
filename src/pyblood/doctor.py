"""Environment diagnostics for PyBlood (`pyblood doctor`)."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Any

from pyblood.compiler import (
    CompileError,
    discover_vcvars64,
    find_blood_executable,
    find_host_compiler,
    find_python_include,
    find_windows_abi3_lib,
    normalize_os,
    select_blood_emit_kind,
)


@dataclass(frozen=True)
class CheckResult:
    """Result of a single environment check."""

    name: str
    status: str  # "ok" | "warn" | "error"
    detail: str
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _check_python() -> list[CheckResult]:
    results: list[CheckResult] = []
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ver_tuple = (sys.version_info.major, sys.version_info.minor)
    if ver_tuple >= (3, 10):
        results.append(CheckResult("python", "ok", f"Python {ver} ({platform.machine()})"))
    else:
        results.append(CheckResult("python", "error", f"Python {ver}", "Requires Python >= 3.10"))

    try:
        inc = find_python_include()
        results.append(CheckResult("python-headers", "ok", str(inc / "Python.h")))
    except CompileError as exc:
        results.append(CheckResult("python-headers", "error", str(exc)))

    if normalize_os() == "windows":
        try:
            lib = find_windows_abi3_lib()
            results.append(CheckResult("python-abi3-lib", "ok", str(lib)))
        except CompileError as exc:
            results.append(CheckResult("python-abi3-lib", "error", str(exc)))
    return results


def _check_blood() -> list[CheckResult]:
    results: list[CheckResult] = []
    blood_bin = find_blood_executable()
    bloodup_bin = shutil.which("bloodup")

    if blood_bin:
        proc = subprocess.run([blood_bin, "--version"], capture_output=True, text=True, check=False)
        ver_text = (
            (proc.stdout or proc.stderr).strip().splitlines()[0]
            if (proc.stdout or proc.stderr).strip()
            else blood_bin
        )
        results.append(CheckResult("blood", "ok" if proc.returncode == 0 else "warn", ver_text))
    else:
        results.append(
            CheckResult(
                "blood",
                "warn",
                "not found on PATH",
                "Install with BloodUp: https://github.com/TargetZero1/bloodup",
            )
        )

    if bloodup_bin:
        results.append(CheckResult("bloodup", "ok", bloodup_bin))
    else:
        results.append(
            CheckResult(
                "bloodup",
                "warn",
                "not found on PATH",
                "Optional recommended toolchain manager: TargetZero1/bloodup",
            )
        )

    emit = select_blood_emit_kind()
    results.append(CheckResult("blood-emit-mode", "ok", emit))
    return results


def _check_compiler() -> CheckResult:
    try:
        cc = find_host_compiler()
        return CheckResult("c-compiler", "ok", f"{cc.kind}: {cc.executable}")
    except CompileError as exc:
        vcvars = discover_vcvars64() if normalize_os() == "windows" else None
        hint = f"Found vcvars64 at {vcvars}" if vcvars else ""
        return CheckResult("c-compiler", "error", str(exc), hint)


def _check_platform_notes() -> list[CheckResult]:
    results: list[CheckResult] = []
    norm_os = normalize_os()

    if norm_os == "windows":
        ambient_inc = os.environ.get("INCLUDE")
        if ambient_inc:
            results.append(
                CheckResult(
                    "ambient-include",
                    "warn",
                    "INCLUDE env var is set",
                    "Ambient INCLUDE can interfere with Clang MSVC auto-discovery (blood#7991)",
                )
            )
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\FileSystem",
            )
            val, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
            winreg.CloseKey(key)
            if val == 1:
                results.append(CheckResult("long-paths", "ok", "LongPathsEnabled=1"))
            else:
                results.append(
                    CheckResult(
                        "long-paths",
                        "warn",
                        "LongPathsEnabled=0",
                        "Deep Blood build paths can fail with errno 2 (blood#2108)",
                    )
                )
        except OSError:
            pass
    elif norm_os == "linux":
        libc_name, libc_ver = platform.libc_ver()
        if libc_name:
            results.append(CheckResult("libc", "ok", f"{libc_name} {libc_ver}"))
        results.append(
            CheckResult(
                "wheel-env",
                "ok",
                "release builds default to BLOOD_NO_RELR=1 BLOOD_CPU=generic",
            )
        )
    elif norm_os == "darwin":
        results.append(
            CheckResult(
                "macos-floor",
                "ok",
                "MACOSX_DEPLOYMENT_TARGET defaults to 14.4 floor",
            )
        )
    return results


def run_doctor() -> list[CheckResult]:
    """Run all environment checks and return structured results."""
    results: list[CheckResult] = []
    results.extend(_check_python())
    results.extend(_check_blood())
    results.append(_check_compiler())
    results.extend(_check_platform_notes())
    return results


def format_doctor_text(results: list[CheckResult]) -> str:
    """Format diagnostic checks for terminal display."""
    lines: list[str] = []
    for item in results:
        tag = item.status.upper().ljust(5)
        lines.append(f"[{tag}] {item.name}: {item.detail}")
        if item.hint:
            lines.append(f"        hint: {item.hint}")
    return "\n".join(lines)
