"""Pure-Python C11 parser for Blood's `--emit-header` output."""

from __future__ import annotations

import re
from pathlib import Path

from pyblood.header_params import (
    iter_extern_decls,
    lower_params,
    normalize_c_type,
    normalize_ws,
    resolve_scalar,
    split_type_and_name,
)
from pyblood.header_types import (
    HOOK_SUFFIXES,
    SCALAR_TYPES,
    ClassBindingSpec,
    ClassMethodSpec,
    CParam,
    EnumDef,
    ExportConst,
    ExportFunction,
    HeaderModule,
    ParamSpec,
    StructDef,
    StructField,
    format_abi3_hex,
    required_abi3_version,
)

__all__ = [
    "HOOK_SUFFIXES",
    "SCALAR_TYPES",
    "ClassBindingSpec",
    "ClassMethodSpec",
    "CParam",
    "EnumDef",
    "ExportConst",
    "ExportFunction",
    "HeaderModule",
    "ParamSpec",
    "StructDef",
    "StructField",
    "format_abi3_hex",
    "has_valid_c_ident",
    "parse_header",
    "parse_header_text",
    "required_abi3_version",
    "strip_c_comments",
]

_IFNDEF_RE = re.compile(r"^\s*#\s*ifndef\s+([A-Za-z_][A-Za-z0-9_]*)\s*$")
_FUNC_MACRO_RE = re.compile(r"^\s*#\s*define\s+[A-Za-z_][A-Za-z0-9_]*\(")
_DEFINE_RE = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(.+?))?\s*$")
_ALIGN_ATTR_RE = re.compile(r"\b(?:BLOOD_ALIGN|BLOOD_ALIGNAS|_Alignas)\s*\([^()]*\)")
_STATIC_ASSERT_RE = re.compile(r"_Static_assert\s*\(([^;]+?)\)\s*;", re.DOTALL)
_RECORD_RE = re.compile(
    r"\btypedef\s+(struct|union)(?:\s+(?:BLOOD_ALIGN|BLOOD_ALIGNAS|_Alignas)\s*\([^()]*\))*"
    r"\s+(?:[A-Za-z_][A-Za-z0-9_]*\s*)?\{([^{}]*)\}\s*([A-Za-z_][A-Za-z0-9_]*)\s*;",
    re.DOTALL,
)
_TYPEDEF_ENUM_RE = re.compile(
    r"\btypedef\s+enum\s+(?:[A-Za-z_][A-Za-z0-9_]*\s*)?\{([^{}]*)\}\s*([A-Za-z_][A-Za-z0-9_]*)\s*;",
    re.DOTALL,
)
_TYPEDEF_OPAQUE_RE = re.compile(
    r"\btypedef\s+(struct|union|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*;"
)
_TYPEDEF_SIMPLE_RE = re.compile(
    r"\btypedef\s+([A-Za-z_][A-Za-z0-9_ \t\*]*?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*;"
)
_INT_LITERAL_RE = re.compile(r"^(?:UINT64_C|INT64_C)\s*\(\s*(-?\d+)\s*\)$")
_SIMPLE_INT_RE = re.compile(r"^(-?\d+)(?:[uUlL]{0,3})$")
_MIN_INT_RE = re.compile(r"^\(\s*-\s*(?:INT64_C\s*\(\s*)?(\d+)\s*\)?\s*-\s*1\s*\)$")
_PARENS_NEG_RE = re.compile(r"^\(\s*-\s*(?:INT64_C\s*\(\s*)?(\d+)\s*\)?\s*\)$")
_IDENT_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_STD_MACROS = frozenset(
    {
        "blood_f16_defined",
        "blood_f16_abi_checked",
        "BLOOD_ALIGNAS",
        "BLOOD_ALIGN",
        "blood_alignas_defined",
        "blood_align_defined",
    }
)


def strip_c_comments(text: str) -> str:
    """Remove C block and line comments while keeping newline positions."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    quote = ""
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == quote:
                in_str = False
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = True
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                out.append(" " * (n - i))
                break
            chunk = text[i : end + 2]
            out.append("\n" * chunk.count("\n"))
            i = end + 2
            continue
        if ch == "/" and nxt == "/":
            end = text.find("\n", i + 2)
            if end == -1:
                break
            i = end
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_const_value(raw: str) -> tuple[str, bool | int | None]:
    val = raw.strip()
    if val == "true":
        return ("bool", True)
    if val == "false":
        return ("bool", False)
    if m := _MIN_INT_RE.match(val):
        return ("int", -int(m.group(1)) - 1)
    if m := _PARENS_NEG_RE.match(val):
        return ("int", -int(m.group(1)))
    if m := _INT_LITERAL_RE.match(val):
        num = int(m.group(1))
        return ("uint" if val.startswith("UINT64_C") else "int", num)
    if m := _SIMPLE_INT_RE.match(val):
        num = int(m.group(1))
        low = val.lower()
        return ("uint" if low.endswith(("u", "ul", "ull")) else "int", num)
    return ("other", None)


def _detect_runtime_hooks(
    decls: list[tuple[str, str, tuple[CParam, ...]]],
) -> tuple[str | None, set[str]]:
    found_by_prefix: dict[str, set[str]] = {}
    all_names = {name for _, name, _ in decls}
    for _, name, params in decls:
        if params:
            continue
        for suffix in HOOK_SUFFIXES:
            marker = f"_{suffix}"
            if name.endswith(marker) and len(name) > len(marker):
                found_by_prefix.setdefault(name[: -len(marker)], set()).add(name)
    for prefix in sorted(found_by_prefix):
        expected = {f"{prefix}_{s}" for s in HOOK_SUFFIXES}
        if expected.issubset(all_names):
            return (prefix, expected)
    return (None, set())


def parse_header_text(text: str, header_path: Path | None = None) -> HeaderModule:
    """Parse Blood-emitted C11 header text into a HeaderModule."""
    clean = strip_c_comments(text)
    include_guard: str | None = None
    last_ifndef: str | None = None
    consts: list[ExportConst] = []

    lines = clean.splitlines()
    for line in lines:
        if im := _IFNDEF_RE.match(line):
            last_ifndef = im.group(1)
            continue
        if _FUNC_MACRO_RE.match(line):
            continue
        if m := _DEFINE_RE.match(line):
            name, raw_val = m.group(1), m.group(2)
            if include_guard is None and last_ifndef == name and raw_val is None:
                include_guard = name
                continue
            if (
                raw_val is None
                or name == include_guard
                or name in _STD_MACROS
                or name.endswith("_defined")
            ):
                continue
            kind, value = _parse_const_value(raw_val)
            consts.append(ExportConst(name=name, raw_value=raw_val, kind=kind, value=value))
        elif line.strip():
            last_ifndef = None

    decl_text = "\n".join(line for line in lines if not line.lstrip().startswith("#"))

    structs: list[StructDef] = []
    for m in _RECORD_RE.finditer(decl_text):
        fields: list[StructField] = []
        for stmt in m.group(2).split(";"):
            stmt_clean = normalize_ws(_ALIGN_ATTR_RE.sub("", stmt))
            if stmt_clean:
                f_type, f_name = split_type_and_name(stmt_clean)
                if f_name:
                    fields.append(StructField(c_type=f_type, name=f_name))
        structs.append(StructDef(kind=m.group(1), name=m.group(3), fields=tuple(fields)))

    enums: list[EnumDef] = []
    for m in _TYPEDEF_ENUM_RE.finditer(decl_text):
        variants: list[tuple[str, str | None]] = []
        for entry in m.group(1).split(","):
            entry_clean = normalize_ws(entry)
            if not entry_clean:
                continue
            if "=" in entry_clean:
                v_name, v_val = entry_clean.split("=", 1)
                variants.append((v_name.strip(), v_val.strip()))
            else:
                variants.append((entry_clean, None))
        enums.append(EnumDef(name=m.group(2), variants=tuple(variants)))

    opaque_types: list[str] = []
    for m in _TYPEDEF_OPAQUE_RE.finditer(decl_text):
        if m.group(3) not in opaque_types:
            opaque_types.append(m.group(3))

    aliases: dict[str, str] = {}
    for m in _TYPEDEF_SIMPLE_RE.finditer(decl_text):
        target, alias = normalize_c_type(m.group(1)), m.group(2)
        if alias not in aliases and target != alias and "{" not in target:
            aliases[alias] = target

    static_asserts = tuple(normalize_ws(m.group(1)) for m in _STATIC_ASSERT_RE.finditer(decl_text))
    raw_decls = iter_extern_decls(decl_text)
    rt_prefix, hook_set = _detect_runtime_hooks(raw_decls)

    functions: list[ExportFunction] = []
    warnings: list[str] = []
    for ret_raw, fn_name, raw_params in raw_decls:
        if fn_name in hook_set:
            continue
        ret_resolved = "void" if ret_raw == "void" else resolve_scalar(ret_raw, aliases)
        params, reason = lower_params(raw_params, aliases)
        if ret_resolved is None:
            reason = f"unsupported return type {ret_raw!r}"
        if reason is not None:
            warnings.append(f"skipped {fn_name}: {reason}")
        functions.append(
            ExportFunction(
                name=fn_name,
                return_type=ret_resolved or ret_raw,
                raw_params=raw_params,
                params=params,
                supported=reason is None,
                unsupported_reason=reason,
            )
        )

    return HeaderModule(
        header_path=header_path,
        include_guard=include_guard,
        rt_prefix=rt_prefix,
        runtime_hooks=tuple(sorted(hook_set)),
        consts=tuple(consts),
        structs=tuple(structs),
        enums=tuple(enums),
        opaque_types=tuple(opaque_types),
        typedef_aliases=aliases,
        static_asserts=static_asserts,
        functions=tuple(functions),
        warnings=tuple(warnings),
    )


def parse_header(path: Path | str) -> HeaderModule:
    """Read and parse a Blood-emitted C11 header file."""
    hdr_path = Path(path).resolve()
    return parse_header_text(hdr_path.read_text(encoding="utf-8"), header_path=hdr_path)


def has_valid_c_ident(name: str) -> bool:
    """Return True if name is a single ASCII C identifier."""
    return bool(_IDENT_TOKEN_RE.fullmatch(name))
