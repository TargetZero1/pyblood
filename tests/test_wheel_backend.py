"""Tests for Mach-O reader, wheel tags, PEP 427 wheel builder, and sdist builder."""

from __future__ import annotations

import base64
import hashlib
import struct
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from pyblood._self_build import build_sdist as self_build_sdist
from pyblood._self_build import build_wheel as self_build_wheel
from pyblood.wheel import (
    build_sdist_archive,
    build_wheel_archive,
    compute_wheel_tag,
    format_metadata,
    read_macho_minos,
)


def _fake_macho_64(minos_major: int, minos_minor: int) -> bytes:
    # mach_header_64 (32 bytes) + LC_BUILD_VERSION (24 bytes)
    minos = (minos_major << 16) | (minos_minor << 8)
    lc = struct.pack("<IIIIII", 0x32, 24, 1, minos, minos, 0)
    hdr = struct.pack("<IIIIIIII", 0xFEEDFACF, 0x0100000C, 0, 6, 1, len(lc), 0, 0)
    return hdr + lc


class TestWheelAndSdist(unittest.TestCase):
    def test_read_macho_minos_and_tag_floor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_old = Path(tmp) / "old.so"
            p_old.write_bytes(_fake_macho_64(13, 0))
            self.assertEqual(read_macho_minos(p_old), (13, 0))
            self.assertEqual(
                compute_wheel_tag(
                    (3, 11), platform_name="darwin", machine="arm64", macho_path=p_old
                ),
                "cp311-abi3-macosx_14_4_arm64",
            )
            p_new = Path(tmp) / "new.so"
            p_new.write_bytes(_fake_macho_64(15, 2))
            self.assertEqual(
                compute_wheel_tag(
                    (3, 10), platform_name="darwin", machine="arm64", macho_path=p_new
                ),
                "cp310-abi3-macosx_15_2_arm64",
            )

    def test_platform_wheel_tags(self) -> None:
        self.assertEqual(
            compute_wheel_tag((3, 11), platform_name="win32", machine="AMD64"),
            "cp311-abi3-win_amd64",
        )
        self.assertEqual(
            compute_wheel_tag((3, 10), platform_name="linux", machine="x86_64"),
            "cp310-abi3-manylinux_2_28_x86_64",
        )
        self.assertEqual(
            compute_wheel_tag((3, 10), platform_name="linux", machine="aarch64"),
            "cp310-abi3-manylinux_2_28_aarch64",
        )

    def test_wheel_record_sha256_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            meta = format_metadata("demo-pkg", "0.1.0", summary="Demo")
            whl = build_wheel_archive(
                out_dir=out,
                dist_name="demo-pkg",
                version="0.1.0",
                tag="cp311-abi3-win_amd64",
                metadata_text=meta,
                files={"demo_pkg/__init__.py": b"x = 1\n"},
            )
            with zipfile.ZipFile(whl) as zf:
                record = zf.read("demo_pkg-0.1.0.dist-info/RECORD").decode("utf-8")
                for line in record.splitlines():
                    arc, digest, size_str = line.split(",")
                    if not digest:
                        self.assertTrue(arc.endswith("/RECORD"))
                        continue
                    data = zf.read(arc)
                    expected = "sha256=" + base64.urlsafe_b64encode(
                        hashlib.sha256(data).digest()
                    ).rstrip(b"=").decode("ascii")
                    self.assertEqual(digest, expected)
                    self.assertEqual(int(size_str), len(data))

    def test_sdist_skips_build_and_vcs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            out = Path(tmp) / "out"
            (proj / "src").mkdir(parents=True)
            (proj / "build").mkdir()
            (proj / ".git").mkdir()
            (proj / "src" / "lib.blood").write_text("namespace p;\n", encoding="utf-8")
            (proj / "build" / "temp.o").write_bytes(b"junk")
            (proj / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
            sdist = build_sdist_archive(
                proj, out, "demo", "0.1.0", format_metadata("demo", "0.1.0")
            )
            with tarfile.open(sdist, "r:gz") as tf:
                names = tf.getnames()
            self.assertIn("demo-0.1.0/PKG-INFO", names)
            self.assertIn("demo-0.1.0/src/lib.blood", names)
            self.assertFalse(any("/build/" in n or "/.git/" in n for n in names))

    def test_self_build_wheel_and_sdist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            whl_name = self_build_wheel(str(out))
            sdist_name = self_build_sdist(str(out))
            self.assertTrue((out / whl_name).is_file())
            self.assertTrue((out / sdist_name).is_file())
            self.assertEqual(whl_name, "pyblood-0.2.0-py3-none-any.whl")


if __name__ == "__main__":
    unittest.main()
