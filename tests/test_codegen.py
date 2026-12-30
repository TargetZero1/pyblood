"""Tests for C11 abi3 shim codegen and .pyi stub generation."""

from __future__ import annotations

import ast
import unittest

from pyblood.codegen_c import generate_c_shim
from pyblood.codegen_pyi import generate_pyi_stub
from pyblood.header import parse_header_text
from tests.test_header import SAMPLE_HEADER, SCALAR_BYTES_HEADER


class TestCodegen(unittest.TestCase):
    def test_generate_c_shim_311(self) -> None:
        hdr = parse_header_text(SAMPLE_HEADER)
        shim = generate_c_shim(
            header=hdr,
            header_include="fastmath_blood.h",
            extension_stem="_fastmath",
            import_name="fastmath._fastmath",
            symbol_prefix="fastmath_",
        )
        self.assertEqual(shim.abi3_version, (3, 11))
        src = shim.source
        self.assertIn("#define Py_LIMITED_API 0x030B0000", src)
        self.assertIn("PyMODINIT_FUNC PyInit__fastmath(void)", src)
        self.assertIn("fastmath_thread_enter()", src)
        self.assertIn("fastmath_last_trap_code()", src)
        self.assertIn("fastmath_last_trap_msg()", src)
        self.assertIn("Py_BEGIN_ALLOW_THREADS", src)
        self.assertIn("PyBuffer_Release(&buf_0)", src)
        self.assertIn('{"add",', src)
        self.assertIn('{"dot",', src)
        self.assertIn("METH_FASTCALL", src)
        self.assertIn("METH_NOARGS", src)
        self.assertIn('"fastmath._fastmath.BloodTrapError"', src)
        self.assertIn("PyTuple_New(2)", src)

    def test_generate_c_shim_310(self) -> None:
        hdr = parse_header_text(SCALAR_BYTES_HEADER)
        shim = generate_c_shim(
            header=hdr,
            header_include="tiny_blood.h",
            extension_stem="_tiny",
            symbol_prefix="tiny_",
            release_gil=False,
        )
        self.assertEqual(shim.abi3_version, (3, 10))
        self.assertIn("#define Py_LIMITED_API 0x030A0000", shim.source)
        self.assertNotIn("PyObject_GetBuffer", shim.source)
        self.assertNotIn("Py_BEGIN_ALLOW_THREADS", shim.source)

    def test_generate_pyi_stub_valid_python(self) -> None:
        hdr = parse_header_text(SAMPLE_HEADER)
        stub = generate_pyi_stub(hdr, symbol_prefix="fastmath_")
        ast.parse(stub)
        self.assertIn("class BloodTrapError(RuntimeError): ...", stub)
        self.assertIn("FASTMATH_VERSION_CODE: int", stub)
        self.assertIn("FASTMATH_ENABLED: bool", stub)
        self.assertIn("def add(a: int, b: int) -> int: ...", stub)
        self.assertIn("def divmod(a: int, b: int) -> tuple[int, int]: ...", stub)
        self.assertIn("def noop() -> None: ...", stub)


if __name__ == "__main__":
    unittest.main()
