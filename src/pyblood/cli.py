"""Command-line interface for PyBlood."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from pyblood import __version__
from pyblood.audit import audit_wheel, format_audit_report
from pyblood.backend import build_extension, build_sdist, build_wheel
from pyblood.ci_template import render_cibuildwheel_workflow
from pyblood.codegen_c import python_name_for_export
from pyblood.config import load_config
from pyblood.doctor import format_doctor_text, run_doctor
from pyblood.header import format_abi3_hex, parse_header, required_abi3_version
from pyblood.scaffold import scaffold_project


def _cmd_init(args: argparse.Namespace) -> int:
    root = scaffold_project(
        args.name,
        target_dir=args.dir,
        min_python=args.min_python,
        with_ci=args.with_ci,
    )
    print(f"created PyBlood project at {root}")
    return 0


def _cmd_ci_template(args: argparse.Namespace) -> int:
    text = render_cibuildwheel_workflow(
        project_name=args.name,
        min_python=args.min_python,
        free_threaded=args.free_threaded,
    )
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"wrote {out_path}")
    else:
        print(text, end="")
    return 0


def _cmd_inspect_header(args: argparse.Namespace) -> int:
    header = parse_header(args.header)
    abi3 = required_abi3_version(header)
    used: set[str] = {"BloodTrapError"}
    funcs: list[dict[str, Any]] = []
    for fn in header.functions:
        py_name = python_name_for_export(fn.name, args.symbol_prefix, used) if fn.supported else ""
        funcs.append(
            {
                "c_name": fn.name,
                "py_name": py_name,
                "return_type": fn.return_type,
                "supported": fn.supported,
                "unsupported_reason": fn.unsupported_reason,
                "uses_py_buffer": fn.uses_py_buffer,
                "params": [
                    {"name": p.name, "kind": p.kind, "c_type": p.c_type, "elem_type": p.elem_type}
                    for p in fn.params
                ],
            }
        )

    payload = {
        "header": str(header.header_path or args.header),
        "include_guard": header.include_guard,
        "rt_prefix": header.rt_prefix,
        "runtime_hooks": list(header.runtime_hooks),
        "abi3_version": f"{abi3[0]}.{abi3[1]}",
        "py_limited_api": format_abi3_hex(abi3),
        "consts": [
            {"name": c.name, "kind": c.kind, "value": c.value, "raw": c.raw_value}
            for c in header.consts
        ],
        "structs": [
            {"kind": s.kind, "name": s.name, "fields": [f"{f.c_type} {f.name}" for f in s.fields]}
            for s in header.structs
        ],
        "enums": [{"name": e.name, "variants": len(e.variants)} for e in header.enums],
        "functions": funcs,
        "static_asserts": list(header.static_asserts),
        "warnings": list(header.warnings),
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"header: {payload['header']}")
    print(f"rt_prefix: {payload['rt_prefix'] or '(none)'} ({len(header.runtime_hooks)} hooks)")
    print(f"abi3: {payload['abi3_version']} ({payload['py_limited_api']})")
    if header.consts:
        print("consts:")
        for c in header.consts:
            print(f"  {c.name}: {c.kind} = {c.value}")
    if header.structs:
        print("records:")
        for s in header.structs:
            print(f"  {s.kind} {s.name} ({len(s.fields)} fields)")
    print("functions:")
    for f in funcs:
        status = f"-> {f['py_name']}" if f["supported"] else f"(skipped: {f['unsupported_reason']})"
        print(f"  {f['c_name']} {status}")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    results = run_doctor()
    if args.json:
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        print(format_doctor_text(results))
    return 1 if any(r.status == "error" for r in results) else 0


def _cmd_develop(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    dest_dir = (
        config.python_source / config.module_name
        if config.has_wrapper_package and config.python_source is not None
        else config.project_dir
    )
    outputs = build_extension(
        config,
        output_dir=dest_dir,
        release=args.release,
        native_cpu=args.native_cpu or None,
        incremental=True,
        force=args.force,
    )
    if outputs.skipped:
        print(f"up-to-date: {outputs.link.extension_path} (pass --force to rebuild)")
        return 0
    print(f"built {outputs.link.extension_path}")
    print(f"wrote {outputs.stub_pyi}")
    if outputs.link.companion_dll is not None:
        print(f"copied {outputs.link.companion_dll}")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    report = audit_wheel(args.wheel)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_audit_report(report))
    return 0 if report.ok else 1


def _cmd_build(args: argparse.Namespace) -> int:
    import os

    project_dir = Path(args.project).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    do_wheel = args.wheel or (not args.wheel and not args.sdist)
    do_sdist = args.sdist or (not args.wheel and not args.sdist)
    settings: dict[str, Any] = {}
    if args.native_cpu:
        settings["native_cpu"] = True
    if args.no_relr:
        settings["no_relr"] = True
    if args.blood_cpu:
        settings["blood_cpu"] = args.blood_cpu

    old_cwd = Path.cwd()
    os.chdir(project_dir)
    try:
        if do_wheel:
            whl = build_wheel(str(out_dir), config_settings=settings)
            print(f"built {out_dir / whl}")
        if do_sdist:
            sdist = build_sdist(str(out_dir), config_settings=settings)
            print(f"built {out_dir / sdist}")
    finally:
        os.chdir(old_cwd)
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    config = load_config(args.project)
    dest_dir = config.project_dir / "build" / "pyblood" / "bench"
    t0 = time.perf_counter()
    outputs = build_extension(config, output_dir=dest_dir, release=True)
    elapsed = time.perf_counter() - t0
    ext_bytes = outputs.link.extension_path.stat().st_size
    print(f"extension: {outputs.link.extension_path}")
    print(f"abi3: {outputs.abi3_version[0]}.{outputs.abi3_version[1]}")
    print(f"size_bytes: {ext_bytes}")
    print(f"build_seconds: {elapsed:.3f}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyblood",
        description="Compile Blood functions into native Python abi3 wheels",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Create a starter Blood + Python extension project")
    p_init.add_argument("name", help="Python module and Blood package name")
    p_init.add_argument("--dir", default=None, help="Destination directory")
    p_init.add_argument("--min-python", default="3.11", help="Minimum Python version (3.10-3.13)")
    p_init.add_argument(
        "--with-ci",
        action="store_true",
        help="Include cibuildwheel + BloodUp GitHub Actions workflow template",
    )
    p_init.set_defaults(func=_cmd_init)

    p_ci = sub.add_parser("ci-template", help="Emit a cibuildwheel + BloodUp workflow template")
    p_ci.add_argument("--name", default="my_ext", help="Extension project name")
    p_ci.add_argument("--min-python", default="3.11", help="Minimum Python version")
    p_ci.add_argument("--free-threaded", action="store_true", help="Enable cp313t/3.14t builds")
    p_ci.add_argument("--out", default=None, help="Optional file path to write YAML")
    p_ci.set_defaults(func=_cmd_ci_template)

    p_insp = sub.add_parser("inspect-header", help="Parse and inspect a Blood-emitted .h header")
    p_insp.add_argument("header", help="Path to <mod>_blood.h")
    p_insp.add_argument("--symbol-prefix", default="", help="Prefix to strip for Python names")
    p_insp.add_argument("--json", action="store_true", help="Emit JSON output")
    p_insp.set_defaults(func=_cmd_inspect_header)

    p_doc = sub.add_parser("doctor", help="Check Python, Blood, BloodUp, and C compiler setup")
    p_doc.add_argument("--json", action="store_true", help="Emit JSON output")
    p_doc.set_defaults(func=_cmd_doctor)

    p_dev = sub.add_parser("develop", help="Compile extension directly into the source tree")
    p_dev.add_argument("--project", default=".", help="Project directory")
    p_dev.add_argument("--release", action="store_true", help="Build Blood core in release mode")
    p_dev.add_argument("--native-cpu", action="store_true", help="Allow host-specific CPU features")
    p_dev.add_argument("--force", action="store_true", help="Force rebuild even when up-to-date")
    p_dev.set_defaults(func=_cmd_develop)

    p_bld = sub.add_parser("build", help="Build abi3 wheel and/or source distribution")
    p_bld.add_argument("--project", default=".", help="Project directory")
    p_bld.add_argument("--out-dir", default="dist", help="Output directory")
    p_bld.add_argument("--wheel", action="store_true", help="Build wheel only")
    p_bld.add_argument("--sdist", action="store_true", help="Build sdist only")
    p_bld.add_argument("--native-cpu", action="store_true", help="Allow host-specific CPU features")
    p_bld.add_argument("--no-relr", action="store_true", help="Force BLOOD_NO_RELR=1 on Linux")
    p_bld.add_argument("--blood-cpu", default=None, help="Explicit BLOOD_CPU target value")
    p_bld.set_defaults(func=_cmd_build)

    p_aud = sub.add_parser("audit", help="Verify wheel RECORD hashes, DLL layout, and hygiene")
    p_aud.add_argument("wheel", help="Path to a .whl file")
    p_aud.add_argument("--json", action="store_true", help="Emit JSON output")
    p_aud.set_defaults(func=_cmd_audit)

    p_bch = sub.add_parser("bench", help="Build a release extension and print size/time metrics")
    p_bch.add_argument("--project", default=".", help="Project directory")
    p_bch.set_defaults(func=_cmd_bench)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
