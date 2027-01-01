"""Environment diagnostics for PyBlood (`pyblood doctor`)."""

from __future__ import annotations

import os
import platform
import re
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
    normalize_machine,
    normalize_os,
    select_blood_emit_kind,
)

_APPLE_CLANG_RE = re.compile(r"Apple clang version\s+(\d+)\.(\d+)", re.IGNORECASE)
_UPSTREAM_CLANG_RE = re.compile(r"\bclang version\s+(\d+)\.(\d+)", re.IGNORECASE)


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


def parse_clang_version(banner: str) -> tuple[bool, tuple[int, int]] | None:
    """Parse (is_apple_clang, (major, minor)) from a `clang --version` banner."""
    if m := _APPLE_CLANG_RE.search(banner):
        return (True, (int(m.group(1)), int(m.group(2))))
    if m := _UPSTREAM_CLANG_RE.search(banner):
        return (False, (int(m.group(1)), int(m.group(2))))
    return None


def check_aarch64_clang_floor(os_name: str, machine: str, banner: str) -> CheckResult | None:
    """Check Blood v0.0.30's non-Windows AArch64 Clang 18+ / Apple Clang 17+ floor."""
    norm_os = normalize_os(os_name)
    norm_arch = normalize_machine(machine)
    if norm_os not in ("linux", "darwin") or norm_arch != "arm64":
        return None
    parsed = parse_clang_version(banner)
    if parsed is None:
        return CheckResult(
            "aarch64-clang-floor",
            "warn",
            "could not parse clang version banner",
            "Blood v0.0.30 requires Clang 18+ or Apple Clang 17+ on non-Windows AArch64",
        )
    is_apple, ver = parsed
    label = "Apple Clang" if is_apple else "Clang"
    floor = (17, 0) if is_apple else (18, 0)
    if ver >= floor:
        return CheckResult(
            "aarch64-clang-floor",
            "ok",
            f"{label} {ver[0]}.{ver[1]} meets Blood v0.0.30 floor ({floor[0]}+)",
        )
    hint = (
        "Install Xcode / Command Line Tools with Apple Clang 17+ or set BLOOD_CC"
        if is_apple
        else (
            "Blood v0.0.30 requires Clang 18+ on Linux arm64 "
            "(install clang-19/lld-19 or set BLOOD_CC)"
        )
    )
    return CheckResult(
        "aarch64-clang-floor",
        "warn",
        f"{label} {ver[0]}.{ver[1]} is below Blood v0.0.30 floor ({floor[0]}+)",
        hint,
    )


def _check_compiler() -> list[CheckResult]:
    try:
        cc = find_host_compiler()
    except CompileError as exc:
        vcvars = discover_vcvars64() if normalize_os() == "windows" else None
        hint = f"Found vcvars64 at {vcvars}" if vcvars else ""
        return [CheckResult("c-compiler", "error", str(exc), hint)]
    out = [CheckResult("c-compiler", "ok", f"{cc.kind}: {cc.executable}")]
    if cc.kind == "clang":
        proc = subprocess.run(
            [cc.executable, "--version"], capture_output=True, text=True, check=False
        )
        banner = (proc.stdout or proc.stderr).strip()
        floor_res = check_aarch64_clang_floor(normalize_os(), platform.machine(), banner)
        if floor_res is not None:
            out.append(floor_res)
    return out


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
    results.extend(_check_compiler())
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
