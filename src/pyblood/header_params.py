"""Extern declaration and parameter lowering helpers for Blood C11 headers."""

from __future__ import annotations

import re

from pyblood.header_types import SCALAR_TYPES, CParam, ParamSpec

_EXTERN_KW_RE = re.compile(r"\bextern\s+")
_FN_PTR_PARAM_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_ \t\*]*?)\s*\(\s*\*\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)\s*\((.*)\)$"
)
_ERR_OUT_NAMES = frozenset({"err_code", "out_err", "err_out", "error_code"})


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_c_type(raw: str) -> str:
    cleaned = normalize_ws(raw)
    cleaned = re.sub(r"\s*\*\s*", " *", cleaned)
    cleaned = re.sub(r"\* +", "* ", cleaned)
    return cleaned.strip()


def split_type_and_name(decl: str) -> tuple[str, str]:
    text = normalize_ws(decl)
    if not text:
        return ("", "")
    match = re.match(r"^(.*?)([A-Za-z_][A-Za-z0-9_]*)$", text)
    if not match:
        return (normalize_c_type(text), "")
    return (normalize_c_type(match.group(1)), match.group(2))


def is_pointer_type(c_type: str) -> bool:
    return "*" in c_type


def is_const_ptr(c_type: str) -> bool:
    if c_type.count("*") != 1:
        return False
    return bool(re.match(r"^const\b", c_type)) or bool(re.search(r"\bconst\s*\*", c_type))


def pointee_type(c_type: str) -> str:
    base = c_type.rsplit("*", 1)[0]
    base = re.sub(r"\bconst\b", "", base)
    return normalize_ws(base)


def resolve_scalar(c_type: str, aliases: dict[str, str]) -> str | None:
    cur = normalize_ws(c_type)
    seen: set[str] = set()
    while cur in aliases and cur not in seen:
        seen.add(cur)
        cur = aliases[cur]
    return cur if cur in SCALAR_TYPES else None


def split_top_level_comma(raw: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(raw):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(raw[start:idx])
            start = idx + 1
    parts.append(raw[start:])
    return parts


def parse_params(raw_params: str) -> tuple[CParam, ...]:
    """Parse a C function parameter list, preserving nested function pointers."""
    cleaned = normalize_ws(raw_params)
    if not cleaned or cleaned == "void":
        return ()
    params: list[CParam] = []
    for idx, part in enumerate(split_top_level_comma(cleaned)):
        piece = normalize_ws(part)
        if fp_match := _FN_PTR_PARAM_RE.match(piece):
            ret_ty = normalize_c_type(fp_match.group(1))
            cb_name = fp_match.group(2)
            arg_tys = normalize_ws(fp_match.group(3))
            params.append(CParam(c_type=f"{ret_ty} (*)({arg_tys})", name=cb_name))
            continue
        c_type, name = split_type_and_name(piece)
        params.append(CParam(c_type=c_type, name=name or f"p{idx}"))
    return tuple(params)


def _match_sink_callback(cb: CParam, aliases: dict[str, str]) -> tuple[str, str] | None:
    fp_match = _FN_PTR_PARAM_RE.match(cb.c_type.replace("(*)", f"(*{cb.name})"))
    if fp_match is None:
        return None
    if normalize_c_type(fp_match.group(1)) != "void":
        return None
    args = parse_params(fp_match.group(3))
    if len(args) != 3:
        return None
    a0, a1, a2 = args
    a0_ty = a0.c_type or a0.name
    a1_ty = a1.c_type or a1.name
    a2_ty = a2.c_type or a2.name
    if not (is_pointer_type(a0_ty) and a0_ty.count("*") == 1 and is_const_ptr(a0_ty)):
        return None
    elem = resolve_scalar(pointee_type(a0_ty), aliases)
    if elem not in ("uint8_t", "unsigned char", "char"):
        return None
    if resolve_scalar(a1_ty, aliases) != "size_t":
        return None
    if not (is_pointer_type(a2_ty) and a2_ty.count("*") == 1 and not is_const_ptr(a2_ty)):
        return None
    if pointee_type(a2_ty) != "void":
        return None
    low_name = cb.name.lower()
    kind = "sink_str" if elem == "char" or "str" in low_name or "utf8" in low_name else "sink_bytes"
    return (kind, elem)


def iter_extern_decls(decl_text: str) -> list[tuple[str, str, tuple[CParam, ...]]]:
    """Extract `extern ret name(params);` declarations supporting nested parentheses."""
    decls: list[tuple[str, str, tuple[CParam, ...]]] = []
    pos = 0
    n = len(decl_text)
    while m := _EXTERN_KW_RE.search(decl_text, pos):
        head_start = m.end()
        if decl_text[head_start : head_start + 3] == '"C"':
            pos = head_start + 3
            continue
        open_paren = decl_text.find("(", head_start)
        semi_before = decl_text.find(";", head_start)
        if open_paren == -1 or (semi_before != -1 and semi_before < open_paren):
            pos = (semi_before + 1) if semi_before != -1 else n
            continue
        depth = 0
        close_paren = -1
        for idx in range(open_paren, n):
            ch = decl_text[idx]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    close_paren = idx
                    break
        if close_paren == -1:
            break
        after = decl_text[close_paren + 1 :].lstrip()
        if not after.startswith(";"):
            pos = close_paren + 1
            continue
        fn_type, fn_name = split_type_and_name(decl_text[head_start:open_paren])
        if fn_name and fn_type != '"C"':
            decls.append((fn_type, fn_name, parse_params(decl_text[open_paren + 1 : close_paren])))
        pos = decl_text.find(";", close_paren + 1) + 1
    return decls


def lower_params(
    raw_params: tuple[CParam, ...],
    aliases: dict[str, str],
) -> tuple[tuple[ParamSpec, ...], str | None]:
    """Lower raw C parameters into high-level Python/FFI ParamSpecs."""
    specs: list[ParamSpec] = []
    seen_sink = False
    seen_err_out = False
    i = 0
    n = len(raw_params)
    while i < n:
        cur = raw_params[i]
        if "(*)" in cur.c_type:
            sink_info = _match_sink_callback(cur, aliases)
            if sink_info is not None and i + 1 < n:
                nxt = raw_params[i + 1]
                is_ctx = (
                    is_pointer_type(nxt.c_type)
                    and nxt.c_type.count("*") == 1
                    and not is_const_ptr(nxt.c_type)
                    and pointee_type(nxt.c_type) == "void"
                )
                if is_ctx:
                    if seen_sink:
                        return (
                            tuple(specs),
                            "multiple sink callbacks on one function are not supported",
                        )
                    seen_sink = True
                    sink_kind, elem_ty = sink_info
                    specs.append(
                        ParamSpec(
                            name=cur.name,
                            kind=sink_kind,
                            c_type=cur.c_type,
                            elem_type=elem_ty,
                            c_params=(cur, nxt),
                        )
                    )
                    i += 2
                    continue
            return (
                tuple(specs),
                f"unsupported function pointer parameter {cur.c_type} {cur.name}",
            )
        if is_pointer_type(cur.c_type) and cur.c_type.count("*") == 1:
            elem_raw = pointee_type(cur.c_type)
            elem = resolve_scalar(elem_raw, aliases)
            if i + 1 < n:
                nxt = raw_params[i + 1]
                nxt_ty = resolve_scalar(nxt.c_type, aliases)
                if nxt_ty == "size_t" and (
                    (cur.name.endswith("_ptr") and nxt.name == f"{cur.name[:-4]}_len")
                    or nxt.name == f"{cur.name}_len"
                ):
                    stem = cur.name[:-4] if cur.name.endswith("_ptr") else cur.name
                    if elem is None:
                        return (
                            tuple(specs),
                            f"unsupported slice element type {elem_raw!r} on parameter {stem!r}",
                        )
                    kind = "slice_ro" if is_const_ptr(cur.c_type) else "slice_rw"
                    specs.append(
                        ParamSpec(
                            name=stem,
                            kind=kind,
                            c_type=cur.c_type,
                            elem_type=elem,
                            c_params=(cur, nxt),
                        )
                    )
                    i += 2
                    continue
            if is_const_ptr(cur.c_type) and elem == "char":
                specs.append(
                    ParamSpec(
                        name=cur.name,
                        kind="cstr",
                        c_type=cur.c_type,
                        elem_type="char",
                        c_params=(cur,),
                    )
                )
                i += 1
                continue
            if (
                not is_const_ptr(cur.c_type)
                and elem in ("int32_t", "uint32_t")
                and cur.name in _ERR_OUT_NAMES
            ):
                if seen_err_out:
                    return (
                        tuple(specs),
                        "multiple err_out parameters on one function are not supported",
                    )
                seen_err_out = True
                specs.append(
                    ParamSpec(
                        name=cur.name,
                        kind="err_out",
                        c_type=cur.c_type,
                        elem_type=elem,
                        c_params=(cur,),
                    )
                )
                i += 1
                continue
            if not is_const_ptr(cur.c_type) and elem is not None:
                specs.append(
                    ParamSpec(
                        name=cur.name,
                        kind="scalar_out",
                        c_type=cur.c_type,
                        elem_type=elem,
                        c_params=(cur,),
                    )
                )
                i += 1
                continue
            return (tuple(specs), f"unsupported pointer parameter {cur.c_type} {cur.name}")
        if is_pointer_type(cur.c_type):
            return (tuple(specs), f"unsupported multi-level pointer {cur.c_type} {cur.name}")
        scalar = resolve_scalar(cur.c_type, aliases)
        if scalar is None:
            return (tuple(specs), f"unsupported parameter type {cur.c_type!r} on {cur.name!r}")
        specs.append(
            ParamSpec(
                name=cur.name, kind="scalar", c_type=scalar, elem_type=scalar, c_params=(cur,)
            )
        )
        i += 1
    return (tuple(specs), None)
