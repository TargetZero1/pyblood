"""Allow running PyBlood via `python -m pyblood`."""

from __future__ import annotations

import sys

from pyblood.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
