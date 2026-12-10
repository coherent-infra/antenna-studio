"""Bundled assets. Antenna Studio's user-facing output (reports, figures, the desktop app) uses the
Poppins typeface, shipped under ``fonts/`` with its licence (SIL Open Font License 1.1, OFL.txt).

The bundled files are Poppins's Latin subset. It has no Greek and no ≤ or ≥, so text falls back
to a second font for those characters (the browser's sans-serif, or DejaVu Sans in figures).
"""

from __future__ import annotations

import base64
from functools import cache
from importlib.resources import files
from pathlib import Path

FONT_FAMILY = "Poppins"
_WEB_WEIGHTS = (400, 500, 600)


def icons_dir() -> Path:
    return Path(str(files("antenna_studio") / "assets" / "icons"))


def fonts_dir() -> Path:
    return Path(str(files("antenna_studio") / "assets" / "fonts"))


@cache
def css_font_faces() -> str:
    """``@font-face`` rules with the web fonts embedded, for self-contained HTML."""
    rules = []
    for w in _WEB_WEIGHTS:
        data = base64.b64encode((fonts_dir() / f"poppins-latin-{w}.woff2").read_bytes()).decode("ascii")
        rules.append(
            f"@font-face {{ font-family: '{FONT_FAMILY}'; font-style: normal; font-weight: {w}; "
            f"font-display: swap; src: url(data:font/woff2;base64,{data}) format('woff2'); }}"
        )
    return "\n".join(rules)


@cache
def register_matplotlib() -> str:
    """Make Poppins available to matplotlib; returns the family name."""
    from matplotlib import font_manager

    for ttf in sorted(fonts_dir().glob("Poppins-*.ttf")):
        font_manager.fontManager.addfont(str(ttf))
    return FONT_FAMILY


def register_qt() -> str:
    """Load the bundled Poppins faces into Qt (a QApplication must exist); returns the family name."""
    from PySide6.QtGui import QFontDatabase

    for ttf in sorted(fonts_dir().glob("Poppins-*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))
    return FONT_FAMILY
