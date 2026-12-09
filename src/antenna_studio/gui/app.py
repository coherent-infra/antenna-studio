"""Desktop application (PySide6). Not available yet; see docs/roadmap.md."""

from __future__ import annotations

import sys


def main() -> None:
    sys.stderr.write(
        "The Antenna Studio desktop app is not available yet (see docs/roadmap.md).\n"
        "Use the command line meanwhile: antenna-studio --help\n"
    )
    raise SystemExit(2)
