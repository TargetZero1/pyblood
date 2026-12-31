"""Two-stage compiler driver: Blood core + host C11 abi3 linker."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path

from pyblood.config import PyBloodConfig


class CompileError(RuntimeError):
    """Raised when Blood compilation or host C linking fails."""


@dataclass(frozen=True)
class HostCompiler:
    """Discovered host C compiler and any required environment overrides."""

    kind: str  # "msvc" | "clang" | "cc"
    executable: str
    env: dict[str, str]


@dataclass(frozen=True)
class BloodCoreArtifact:
    """Outputs produced by Stage 1 (`blood build`)."""

    header_path: Path
    core_path: Path
    import_lib: Path | None
    runtime_dll: Path | None
    emit_kind: str  # "staticlib" | "cdylib"


@dataclass(frozen=True)
class LinkResult:
    """Outputs produced by Stage 3 (host C linker)."""

    extension_path: Path
    companion_dll: Path | None
    compiler_kind: str


def normalize_machine(machine: str | None = None) -> str:
    raw = (machine or platform.machine()).lower()
    if raw in ("amd64", "x86_64", "x64"):
        return "x86_64"
    if raw in ("arm64", "aarch64"):
        return "arm64"
    return raw


def normalize_os(os_name: str | None = None) -> str:
    raw = (os_name or sys.platform).lower()
    if raw.startswith("win"):
        return "windows"
    if raw == "darwin" or raw.startswith("mac"):
        return "darwin"
    if raw.startswith("linux"):
        return "linux"
    return raw


def select_blood_emit_kind(os_name: str | None = None, machine: str | None = None) -> str:
    """Choose staticlib vs cdylib per Blood's supported staticlib targets."""
    norm_os = normalize_os(os_name)
    norm_arch = normalize_machine(machine)
    if norm_os == "linux" and norm_arch in ("x86_64", "arm64"):
        return "staticlib"
    if norm_os == "darwin" and norm_arch == "arm64":
        return "staticlib"
    return "cdylib"


def extension_filename(stem: str, os_name: str | None = None) -> str:
    """Return the platform-standard abi3 or free-threaded extension filename."""
    if os_name is None and sysconfig.get_config_var("Py_GIL_DISABLED") == 1:
        return f"{stem}{sysconfig.get_config_var('EXT_SUFFIX')}"
    return f"{stem}.pyd" if normalize_os(os_name) == "windows" else f"{stem}.abi3.so"


def find_python_include() -> Path:
    """Locate CPython's header directory containing Python.h."""
    candidates: list[str | None] = [
        sysconfig.get_path("include"),
        sysconfig.get_config_var("INCLUDEPY"),
    ]
    for cand in candidates:
        if cand:
            path = Path(cand)
            if (path / "Python.h").is_file():
                return path
    raise CompileError("could not locate Python.h; install Python development headers")


def find_windows_abi3_lib() -> Path:
    """Locate python3.lib (never python3XX.lib) for Windows abi3 linking."""
    prefixes = [sys.base_prefix, sys.prefix]
    for prefix in prefixes:
        lib_path = Path(prefix) / "libs" / "python3.lib"
        if lib_path.is_file():
            return lib_path
    raise CompileError(
        "could not locate python3.lib under sys.base_prefix/libs; "
        "ensure CPython limited API import libraries are installed"
    )


def _find_vswhere() -> Path | None:
    prog_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    candidate = Path(prog_files_x86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    return candidate if candidate.is_file() else None


def _load_vcvars_env(vcvars_bat: Path) -> dict[str, str]:
    cmdline = f'cmd.exe /d /s /c "call "{vcvars_bat}" >nul && set"'
    proc = subprocess.run(
        cmdline,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise CompileError(f"vcvars64.bat failed ({proc.returncode}): {proc.stderr.strip()}")
    env: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key:
            env[key] = val
    return env


def discover_vcvars64() -> Path | None:
    """Find MSVC Build Tools vcvars64.bat on Windows."""
    vswhere = _find_vswhere()
    if vswhere is not None:
        proc = subprocess.run(
            [
                str(vswhere),
                "-latest",
                "-products",
                "*",
                "-requires",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                "-property",
                "installationPath",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            install_dir = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
            if install_dir:
                bat = Path(install_dir) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
                if bat.is_file():
                    return bat
    for root in (
        r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools",
        r"C:\Program Files\Microsoft Visual Studio\2022\Community",
        r"C:\Program Files\Microsoft Visual Studio\2022\Professional",
        r"C:\Program Files\Microsoft Visual Studio\2022\Enterprise",
    ):
        bat = Path(root) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        if bat.is_file():
            return bat
    return None


def find_host_compiler(prefer_clang: bool = False) -> HostCompiler:
    """Discover a usable host C11 compiler and environment."""
    base_env = dict(os.environ)
    norm_os = normalize_os()

    if norm_os == "windows":
        if prefer_clang:
            clang = shutil.which("clang")
            if clang:
                return HostCompiler(kind="clang", executable=clang, env=base_env)
        cl = shutil.which("cl")
        if cl:
            return HostCompiler(kind="msvc", executable=cl, env=base_env)
        vcvars = discover_vcvars64()
        if vcvars is not None:
            vc_env = _load_vcvars_env(vcvars)
            cl_path = shutil.which("cl", path=vc_env.get("PATH"))
            if cl_path:
                return HostCompiler(kind="msvc", executable=cl_path, env=vc_env)
        clang = shutil.which("clang")
        if clang:
            return HostCompiler(kind="clang", executable=clang, env=base_env)
        raise CompileError(
            "no host C compiler found on Windows; install MSVC Build Tools or LLVM clang"
        )

    cc_env = os.environ.get("CC")
    candidates = ([cc_env] if cc_env else []) + ["clang", "cc", "gcc"]
    for cand in candidates:
        found = shutil.which(cand)
        if found:
            kind = "clang" if "clang" in Path(found).name.lower() else "cc"
            return HostCompiler(kind=kind, executable=found, env=base_env)
    raise CompileError("no host C compiler found; install clang or gcc")


def find_blood_executable() -> str | None:
    """Locate the blood compiler on PATH or in BloodUp's native toolchain directory."""
    on_path = shutil.which("blood")
    if on_path:
        return on_path
    norm_os = normalize_os()
    if norm_os == "windows":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            tc_root = Path(local_app) / "Blood"
            for cand in (tc_root / "bin" / "blood.exe", tc_root / "default" / "bin" / "blood.exe"):
                if cand.is_file():
                    return str(cand)
    else:
        home = Path.home()
        for cand in (home / ".blood" / "bin" / "blood", home / ".blood" / "default" / "blood"):
            if cand.is_file():
                return str(cand)
    return None


def build_blood_command(
    config: PyBloodConfig,
    build_dir: Path,
    blood_bin: str = "blood",
    release: bool = True,
    native_cpu: bool | None = None,
    no_relr: bool | None = None,
    blood_cpu: str | None = None,
    os_name: str | None = None,
    machine: str | None = None,
    base_env: dict[str, str] | None = None,
) -> tuple[list[str], dict[str, str], BloodCoreArtifact]:
    """Construct the Stage 1 `blood build` argv, env overrides, and expected artifact paths."""
    norm_os = normalize_os(os_name)
    emit_kind = select_blood_emit_kind(norm_os, machine)
    header_path = build_dir / f"{config.module_name}_blood.h"
    if emit_kind == "staticlib":
        core_path = build_dir / f"lib{config.module_name}_blood.a"
        import_lib: Path | None = None
        runtime_dll: Path | None = None
    elif norm_os == "windows":
        core_path = build_dir / f"{config.module_name}_blood.dll"
        import_lib = build_dir / f"{config.module_name}_blood.lib"
        runtime_dll = core_path
    else:
        ext = ".dylib" if norm_os == "darwin" else ".so"
        core_path = build_dir / f"lib{config.module_name}_blood{ext}"
        import_lib = None
        runtime_dll = core_path

    cmd = [blood_bin, "build", config.blood_package]
    if release:
        cmd.append("--release")
    if config.blood_target:
        cmd.extend(["--target", config.blood_target])
    cmd.extend(
        [
            "--emit",
            emit_kind,
            "--rt-prefix",
            config.rt_prefix,
            "--emit-header",
            str(header_path),
            "-o",
            str(core_path),
        ]
    )

    env = dict(os.environ if base_env is None else base_env)
    use_native = config.native_cpu if native_cpu is None else native_cpu
    if norm_os == "linux" and release:
        if no_relr is True or (no_relr is None and not use_native):
            env.setdefault("BLOOD_NO_RELR", "1")
        if blood_cpu:
            env["BLOOD_CPU"] = blood_cpu
        elif config.blood_cpu:
            env["BLOOD_CPU"] = config.blood_cpu
        elif not use_native:
            env.setdefault("BLOOD_CPU", "generic")
    elif blood_cpu:
        env["BLOOD_CPU"] = blood_cpu
    if norm_os == "darwin":
        env.setdefault("MACOSX_DEPLOYMENT_TARGET", "14.4")

    return (
        cmd,
        env,
        BloodCoreArtifact(
            header_path=header_path,
            core_path=core_path,
            import_lib=import_lib,
            runtime_dll=runtime_dll,
            emit_kind=emit_kind,
        ),
    )


def compile_blood_core(
    config: PyBloodConfig,
    build_dir: Path,
    release: bool = True,
    native_cpu: bool | None = None,
    no_relr: bool | None = None,
    blood_cpu: str | None = None,
) -> BloodCoreArtifact:
    """Stage 1: invoke `blood build` to emit the native library and verified C header."""
    blood_bin = find_blood_executable()
    if blood_bin is None:
        raise CompileError(
            "blood compiler not found on PATH; install it with BloodUp "
            "(https://github.com/TargetZero1/bloodup)"
        )
    build_dir.mkdir(parents=True, exist_ok=True)
    cmd, env, artifact = build_blood_command(
        config=config,
        build_dir=build_dir,
        blood_bin=blood_bin,
        release=release,
        native_cpu=native_cpu,
        no_relr=no_relr,
        blood_cpu=blood_cpu,
    )
    proc = subprocess.run(cmd, cwd=str(config.project_dir), env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise CompileError(
            f"blood build failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}".strip()
        )
    if not artifact.header_path.is_file():
        raise CompileError(f"blood build did not produce expected header {artifact.header_path}")
    if not artifact.core_path.is_file():
        raise CompileError(f"blood build did not produce expected artifact {artifact.core_path}")
    if artifact.import_lib is not None and not artifact.import_lib.is_file():
        raise CompileError(
            f"blood build did not produce expected import library {artifact.import_lib}"
        )
    return artifact


def link_python_extension(
    shim_c: Path,
    header_dir: Path,
    output_dir: Path,
    extension_stem: str,
    core_lib: Path | None = None,
    extra_c_sources: tuple[Path, ...] = (),
    runtime_dll: Path | None = None,
    project_root: Path | None = None,
    extra_cflags: tuple[str, ...] = (),
    extra_ldflags: tuple[str, ...] = (),
    build_dir: Path | None = None,
    compiler: HostCompiler | None = None,
) -> LinkResult:
    """Stage 3: compile and link the C11 abi3 shim into a Python extension module."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = build_dir or output_dir
    work_dir.mkdir(parents=True, exist_ok=True)
    norm_os = normalize_os()
    py_inc = find_python_include()
    cc = compiler or find_host_compiler()
    out_path = output_dir / extension_filename(extension_stem, norm_os)
    root_trim = str((project_root or shim_c.parent).resolve())
    sources = [str(shim_c), *(str(s) for s in extra_c_sources)]

    if cc.kind == "msvc":
        py_lib = find_windows_abi3_lib()
        implib = work_dir / f"{extension_stem}.implib"
        expfile = work_dir / f"{extension_stem}.exp"
        obj_dir = f"{work_dir}\\"
        cmd = [
            cc.executable,
            "/nologo",
            "/O2",
            "/MD",
            "/DNDEBUG",
            "/std:c11",
            "/W4",
            f"/d1trimfile:{root_trim}",
            f"/Fo:{obj_dir}",
            f"/I{py_inc}",
            f"/I{header_dir}",
            *extra_cflags,
            *sources,
            f"/Fe:{out_path}",
            "/link",
            "/DLL",
            f"/IMPLIB:{implib}",
            f"/LIBPATH:{py_lib.parent}",
            py_lib.name,
        ]
        if core_lib is not None:
            cmd.append(str(core_lib))
        cmd.extend(extra_ldflags)
        proc = subprocess.run(cmd, env=cc.env, capture_output=True, text=True, check=False)
        for stale in (implib, expfile):
            if stale.is_file():
                stale.unlink(missing_ok=True)
    elif norm_os == "windows":
        py_lib = find_windows_abi3_lib()
        cmd = [
            cc.executable,
            "-O3",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-shared",
            f"-fmacro-prefix-map={root_trim}=pyblood",
            f"-I{py_inc}",
            f"-I{header_dir}",
            *extra_cflags,
            *sources,
            f"-L{py_lib.parent}",
            "-lpython3",
        ]
        if core_lib is not None:
            cmd.append(str(core_lib))
        cmd.extend([*extra_ldflags, "-o", str(out_path)])
        proc = subprocess.run(cmd, env=cc.env, capture_output=True, text=True, check=False)
    elif norm_os == "darwin":
        cmd = [
            cc.executable,
            "-O3",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-bundle",
            "-undefined",
            "dynamic_lookup",
            f"-fmacro-prefix-map={root_trim}=pyblood",
            f"-I{py_inc}",
            f"-I{header_dir}",
            *extra_cflags,
            *sources,
        ]
        if core_lib is not None:
            cmd.append(str(core_lib))
        cmd.extend([*extra_ldflags, "-o", str(out_path)])
        proc = subprocess.run(cmd, env=cc.env, capture_output=True, text=True, check=False)
    else:
        cmd = [
            cc.executable,
            "-O3",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-fPIC",
            "-shared",
            f"-fmacro-prefix-map={root_trim}=pyblood",
            f"-I{py_inc}",
            f"-I{header_dir}",
            *extra_cflags,
            *sources,
        ]
        if core_lib is not None:
            cmd.append(str(core_lib))
        cmd.extend(["-lm", "-ldl", "-lpthread", *extra_ldflags, "-o", str(out_path)])
        proc = subprocess.run(cmd, env=cc.env, capture_output=True, text=True, check=False)

    if proc.returncode != 0:
        raise CompileError(
            f"host C link failed ({proc.returncode}) using {cc.kind}:\n"
            f"{proc.stdout}\n{proc.stderr}".strip()
        )
    if not out_path.is_file():
        raise CompileError(f"linker did not produce expected extension {out_path}")

    companion_dst: Path | None = None
    if runtime_dll is not None and runtime_dll.is_file():
        companion_dst = output_dir / runtime_dll.name
        if runtime_dll.resolve() != companion_dst.resolve():
            shutil.copy2(runtime_dll, companion_dst)

    return LinkResult(
        extension_path=out_path,
        companion_dll=companion_dst,
        compiler_kind=cc.kind,
    )
