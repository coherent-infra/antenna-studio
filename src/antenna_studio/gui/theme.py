"""The desktop app's look: the reports' palette and Poppins, as one Qt style sheet."""

from __future__ import annotations

INK = "#1f2933"
MUTED = "#5f6b76"
RULE = "#dfe3e7"
SOFT = "#f5f7f9"
ACCENT = "#1d5c8c"
ACCENT_DARK = "#174a71"
ACCENT_SOFT = "#e7f0f7"
PASS = "#2e7d32"
PASS_BG = "#e8f3e9"
FAIL = "#b3261e"
FAIL_BG = "#fbe9e7"
WARN = "#8a5a00"
WARN_BG = "#fdf3e1"

BADGE = {
    "met": (PASS, PASS_BG),
    "verified": (PASS, PASS_BG),
    "not_met": (FAIL, FAIL_BG),
    "failed": (FAIL, FAIL_BG),
    "unverified": (WARN, WARN_BG),
    "running": (ACCENT, ACCENT_SOFT),
    "neutral": (MUTED, "#eef1f4"),
}


FALLBACK_FONTS = ("Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans")  # for characters Poppins lacks (Greek)


def stylesheet(family: str) -> str:
    from antenna_studio.assets import icons_dir

    chevron = (icons_dir() / "chevron-down.svg").as_posix()
    fonts = ", ".join(f'"{f}"' for f in (family, *FALLBACK_FONTS))
    return f"""
* {{ font-family: {fonts}; color: {INK}; }}
QMainWindow, QWidget#page {{ background: {SOFT}; }}
QWidget#sidebar {{ background: #ffffff; border-right: 1px solid {RULE}; }}
QLabel#brand {{ font-size: 15px; font-weight: 600; padding: 18px 18px 2px 18px; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 11px; padding: 0 18px 14px 18px; }}
QPushButton#nav {{
    text-align: left; padding: 9px 18px; border: none; border-radius: 0; background: transparent;
    font-size: 13px; color: {MUTED}; border-left: 3px solid transparent;
}}
QPushButton#nav:hover {{ background: {SOFT}; color: {INK}; }}
QPushButton#nav:checked {{ color: {ACCENT}; font-weight: 600; background: {ACCENT_SOFT};
    border-left: 3px solid {ACCENT}; }}
QLabel#title {{ font-size: 21px; font-weight: 600; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 12px; }}
QFrame#card {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; }}
QFrame#banner {{ background: {ACCENT_SOFT}; border-bottom: 1px solid {RULE}; }}
QLabel#bannerText {{ color: {ACCENT_DARK}; font-size: 12.5px; font-weight: 500; }}
QLabel#cardTitle {{ font-size: 13px; font-weight: 600; }}
QLabel#hint, QLabel#note {{ color: {MUTED}; font-size: 11.5px; }}
QLabel#error {{ color: {FAIL}; font-size: 12px; }}
QLabel#fieldLabel {{ color: {MUTED}; font-size: 11.5px; font-weight: 500; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {{
    background: #ffffff; border: 1px solid {RULE}; border-radius: 6px; padding: 6px 8px; font-size: 13px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled {{ color: #a6aeb5; background: {SOFT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #c9d0d6; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #a9b2ba; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QComboBox QAbstractItemView {{ border: 1px solid {RULE}; selection-background-color: {ACCENT_SOFT};
    selection-color: {INK}; outline: none; }}
QPushButton {{
    background: #ffffff; border: 1px solid {RULE}; border-radius: 6px; padding: 7px 16px; font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton:disabled {{ color: #a6aeb5; border-color: {RULE}; }}
QPushButton#primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: #ffffff; }}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; color: #ffffff; }}
QPushButton#primary:disabled {{ background: #a9c1d6; border-color: #a9c1d6; color: #ffffff; }}
QPushButton#danger {{ color: {FAIL}; }}
QPushButton#danger:hover {{ border-color: {FAIL}; }}
QPushButton#danger:disabled {{ color: #a6aeb5; border-color: {RULE}; }}
QCheckBox {{ font-size: 13px; spacing: 8px; }}
QTableWidget {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; gridline-color: transparent;
    font-size: 12.5px; selection-background-color: {ACCENT_SOFT}; selection-color: {INK}; }}
QTableWidget::item {{ padding: 6px 10px; border-bottom: 1px solid {RULE}; }}
QHeaderView::section {{ background: {SOFT}; color: {MUTED}; font-size: 11.5px; font-weight: 500; border: none;
    border-bottom: 1px solid #c5ccd3; padding: 7px 10px; }}
QPlainTextEdit {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 6px; padding: 6px;
    font-size: 13px; selection-background-color: {ACCENT}; selection-color: #ffffff; }}
QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#console {{ background: #fbfcfd; border: 1px solid {RULE}; border-radius: 6px;
    font-family: "Consolas", monospace; font-size: 11.5px; color: {INK}; padding: 6px; }}
QProgressBar {{ border: none; background: #e9edf0; border-radius: 3px; height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QScrollArea {{ border: none; background: transparent; }}
QStatusBar {{ background: #ffffff; border-top: 1px solid {RULE}; color: {MUTED}; font-size: 11.5px; }}
QToolTip {{ background: {INK}; color: #ffffff; border: none; padding: 6px 8px; font-size: 12px; }}
"""


def badge_css(kind: str) -> str:
    fg, bg = BADGE.get(kind, BADGE["neutral"])
    return (
        f"color: {fg}; background: {bg}; border-radius: 10px; padding: 3px 12px; font-size: 11.5px; font-weight: 500;"
    )
