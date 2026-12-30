"""Sample fastmath package wrapping the native Blood abi3 extension."""

from __future__ import annotations

import os
import sys
from pathlib import Path

if sys.platform == "win32":
    _pkg_dir = Path(__file__).resolve().parent
    if _pkg_dir.is_dir():
        os.add_dll_directory(str(_pkg_dir))

from . import _fastmath as _native
from ._fastmath import *

__all__ = [name for name in dir(_native) if not name.startswith("_")]
