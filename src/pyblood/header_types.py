"""Data models and C11 type helpers for PyBlood's header parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

HOOK_SUFFIXES: tuple[str, ...] = (
    "thread_enter",
    "thread_leave",
    "last_trap_code",
    "last_trap_msg",
    "cdylib_last_trap",
)

SCALAR_TYPES: frozenset[str] = frozenset(
    {
        "bool",
        "int8_t",
        "int16_t",
        "int32_t",
        "int64_t",
        "uint8_t",
        "uint16_t",
        "uint32_t",
        "uint64_t",
        "size_t",
        "ssize_t",
        "ptrdiff_t",
        "intptr_t",
        "uintptr_t",
        "float",
        "double",
        "char",
        "signed char",
        "unsigned char",
        "short",
        "unsigned short",
        "int",
        "unsigned int",
        "long",
        "unsigned long",
        "long long",
        "unsigned long long",
    }
)


@dataclass(frozen=True)
class ExportConst:
    """An exported C `#define` constant from Blood `@export("NAME") const`."""

    name: str
    raw_value: str
    kind: str  # "bool" | "int" | "uint" | "other"
    value: bool | int | None


@dataclass(frozen=True)
class StructField:
    """A single field inside a `@repr(C)` struct or union."""

    c_type: str
    name: str


@dataclass(frozen=True)
class StructDef:
    """A `@repr(C)` struct or union definition."""

    kind: str  # "struct" | "union"
    name: str
    fields: tuple[StructField, ...]


@dataclass(frozen=True)
class EnumDef:
    """A `@repr(C, uN|iN)` enum definition."""

    name: str
    variants: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True)
class CParam:
    """Raw parsed C function parameter."""

    c_type: str
    name: str


@dataclass(frozen=True)
class ParamSpec:
    """High-level Python-facing parameter lowered from one or two C parameters."""

    name: str
    # "scalar" | "slice_ro" | "slice_rw" | "scalar_out" | "cstr"
    # | "sink_bytes" | "sink_str" | "err_out" | "unsupported"
    kind: str
    c_type: str
    elem_type: str = ""
    c_params: tuple[CParam, ...] = ()


@dataclass(frozen=True)
class ExportFunction:
    """A single exported Blood function declaration."""

    name: str
    return_type: str
    raw_params: tuple[CParam, ...]
    params: tuple[ParamSpec, ...]
    supported: bool
    unsupported_reason: str | None = None

    @property
    def uses_py_buffer(self) -> bool:
        """Return True if this function needs CPython's Py_buffer Limited API (3.11+)."""
        for param in self.params:
            if param.kind == "slice_rw":
                return True
            if param.kind == "slice_ro" and param.elem_type not in ("uint8_t", "unsigned char"):
                return True
        return False

    @property
    def has_out_params(self) -> bool:
        return any(p.kind == "scalar_out" for p in self.params)

    @property
    def has_sink(self) -> bool:
        return any(p.kind in ("sink_bytes", "sink_str") for p in self.params)

    @property
    def sink_param(self) -> ParamSpec | None:
        return next((p for p in self.params if p.kind in ("sink_bytes", "sink_str")), None)

    @property
    def has_err_out(self) -> bool:
        return any(p.kind == "err_out" for p in self.params)

    @property
    def err_out_param(self) -> ParamSpec | None:
        return next((p for p in self.params if p.kind == "err_out"), None)


@dataclass(frozen=True)
class ClassMethodSpec:
    """A method or staticmethod bound onto a generated PyType_Spec class."""

    py_name: str
    fn: ExportFunction
    self_param_index: int
    is_static: bool = False


@dataclass(frozen=True)
class ClassBindingSpec:
    """A Python class binding over an opaque std.hot handle."""

    name: str
    handle_type: str
    new_fn: ExportFunction | None
    drop_fn: ExportFunction | None
    methods: tuple[ClassMethodSpec, ...]


@dataclass(frozen=True)
class HeaderModule:
    """Parsed representation of a Blood `<mod>_blood.h` header."""

    header_path: Path | None
    include_guard: str | None
    rt_prefix: str | None
    runtime_hooks: tuple[str, ...]
    consts: tuple[ExportConst, ...]
    structs: tuple[StructDef, ...]
    enums: tuple[EnumDef, ...]
    opaque_types: tuple[str, ...]
    typedef_aliases: dict[str, str]
    static_asserts: tuple[str, ...]
    functions: tuple[ExportFunction, ...]
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def supported_functions(self) -> tuple[ExportFunction, ...]:
        return tuple(fn for fn in self.functions if fn.supported)

    def hook_name(self, suffix: str) -> str | None:
        if self.rt_prefix is None:
            return None
        full = f"{self.rt_prefix}_{suffix}"
        return full if full in self.runtime_hooks else None


def required_abi3_version(
    header: HeaderModule,
    min_python: tuple[int, int] = (3, 10),
) -> tuple[int, int]:
    """Select the minimum CPython Limited API version required by header exports.

    METH_FASTCALL and PyUnicode_AsUTF8AndSize require 3.10 (0x030A0000).
    Py_buffer / PyObject_GetBuffer / PyBuffer_Release require 3.11 (0x030B0000).
    """
    floor = max(min_python, (3, 10))
    if any(fn.uses_py_buffer for fn in header.supported_functions):
        return max(floor, (3, 11))
    return floor


def format_abi3_hex(version: tuple[int, int]) -> str:
    """Format a (major, minor) tuple as a Py_LIMITED_API hex constant."""
    major, minor = version
    return f"0x{major:02X}{minor:02X}0000"
