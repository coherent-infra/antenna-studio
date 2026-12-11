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
HOVER = "#f2f6fa"  # a row or control under the mouse
LINE = "#e6eaee"  # card edges and row rules: lighter than RULE
FIELD_HOVER = "#b9c4ce"


def stylesheet(family: str) -> str:
    from antenna_studio.assets import icons_dir

    chevron = (icons_dir() / "chevron-down.svg").as_posix()
    check = (icons_dir() / "check.svg").as_posix()
    fonts = ", ".join(f'"{f}"' for f in (family, *FALLBACK_FONTS))
    return f"""
* {{ font-family: {fonts}; color: {INK}; }}
QMainWindow, QWidget#page {{ background: {SOFT}; }}
QWidget#sidebar {{ background: #ffffff; border-right: 1px solid {LINE}; }}
QLabel#brand {{ font-size: 15px; font-weight: 600; padding: 20px 20px 2px 20px; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 11px; padding: 0 20px 16px 20px; }}
QPushButton#nav {{
    text-align: left; padding: 9px 14px; margin: 1px 10px; border: none; border-radius: 8px;
    background: transparent; font-size: 13px; color: {MUTED};
}}
QPushButton#nav:hover {{ background: {HOVER}; color: {INK}; }}
QPushButton#nav:pressed {{ background: #e6edf4; }}
QPushButton#nav:checked {{ color: {ACCENT}; font-weight: 600; background: {ACCENT_SOFT}; }}
QLabel#title {{ font-size: 22px; font-weight: 600; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 12.5px; }}
QFrame#card {{ background: #ffffff; border: 1px solid {LINE}; border-radius: 12px; }}
QFrame#banner {{ background: {ACCENT_SOFT}; border-bottom: 1px solid {RULE}; }}
QLabel#bannerText {{ color: {ACCENT_DARK}; font-size: 12.5px; font-weight: 500; }}
QLabel#cardTitle {{ font-size: 13.5px; font-weight: 600; }}
QLabel#sectionTitle {{ font-size: 12.5px; font-weight: 600; color: {INK}; padding-top: 4px; }}
QLabel#hint, QLabel#note {{ color: {MUTED}; font-size: 11.5px; }}
QLabel#error {{ color: {FAIL}; font-size: 12px; }}
QLabel#fieldLabel {{ color: {MUTED}; font-size: 11.5px; font-weight: 500; }}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {{
    background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; padding: 7px 10px; font-size: 13px;
    selection-background-color: {ACCENT};
}}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {{ border-color: {FIELD_HOVER}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT}; background: #fbfdff; }}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled {{ color: #a6aeb5; background: {SOFT};
    border-color: {LINE}; }}
QLineEdit#cell {{ border-radius: 6px; padding: 4px 8px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; padding: 4px;
    selection-background-color: {ACCENT_SOFT}; selection-color: {ACCENT_DARK}; outline: none; }}
QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 10px; border-radius: 6px; color: {INK}; }}
QComboBox QAbstractItemView::item:selected {{ background: {HOVER}; color: {ACCENT_DARK}; }}
QComboBox QAbstractItemView::item:hover {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cdd4da; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #a9b2ba; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #cdd4da; border-radius: 3px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: #a9b2ba; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QPushButton {{
    background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; padding: 8px 18px; font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; background: {HOVER}; }}
QPushButton:pressed {{ background: {ACCENT_SOFT}; }}
QPushButton:disabled {{ color: #a6aeb5; border-color: {LINE}; background: #ffffff; }}
QPushButton#primary {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: #ffffff; }}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; border-color: {ACCENT_DARK}; color: #ffffff; }}
QPushButton#primary:pressed {{ background: #123c5c; }}
QPushButton#primary:disabled {{ background: #a9c1d6; border-color: #a9c1d6; color: #ffffff; }}
QPushButton#danger {{ color: {FAIL}; }}
QPushButton#danger:hover {{ border-color: {FAIL}; background: {FAIL_BG}; }}
QPushButton#danger:disabled {{ color: #a6aeb5; border-color: {LINE}; background: #ffffff; }}
QPushButton#ghost {{ border: none; background: transparent; color: {ACCENT}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {ACCENT_SOFT}; }}
QPushButton#ghost:disabled {{ color: #a6aeb5; }}
QPushButton::menu-indicator {{ image: url("{chevron}"); subcontrol-position: right center; right: 8px;
    width: 10px; height: 10px; }}
QPushButton#segment {{ border: none; border-radius: 7px; background: transparent; color: {MUTED};
    padding: 6px 14px; font-size: 12.5px; }}
QPushButton#segment:hover {{ color: {INK}; background: rgba(255, 255, 255, 0.6); }}
QPushButton#segment:checked {{ background: #ffffff; color: {ACCENT}; font-weight: 600;
    border: 1px solid {LINE}; }}
QFrame#segments {{ background: #eef2f5; border-radius: 9px; }}
QMenu {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; font-size: 13px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
QCheckBox {{ font-size: 13px; spacing: 9px; }}
QCheckBox::indicator, QTableWidget::indicator {{ width: 16px; height: 16px; border: 1px solid #b8c2cc;
    border-radius: 5px; background: #ffffff; }}
QCheckBox::indicator:hover, QTableWidget::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QTableWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    image: url("{check}"); }}
QCheckBox::indicator:disabled {{ background: {SOFT}; border-color: {LINE}; }}
QTableWidget QLineEdit {{ border: 1px solid {ACCENT}; border-radius: 6px; padding: 2px 8px; background: #ffffff; }}
QTableWidget, QListWidget {{ background: #ffffff; border: 1px solid {LINE}; border-radius: 10px;
    gridline-color: transparent; font-size: 12.5px; outline: none; }}
QTableWidget::item {{ padding: 6px 12px; border: none; background: transparent; }}
QTableWidget::item:selected, QTableWidget::item:hover {{ background: transparent; color: {INK}; }}
QListWidget {{ padding: 4px; }}
QListWidget::item {{ padding: 8px 10px; border-radius: 7px; margin: 1px 0; }}
QListWidget::item:hover {{ background: {HOVER}; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; font-weight: 600; }}
QHeaderView::section {{ background: #fafbfc; color: {MUTED}; font-size: 11.5px; font-weight: 500; border: none;
    border-bottom: 1px solid {RULE}; padding: 9px 12px; }}
QPlainTextEdit {{ background: #ffffff; border: 1px solid {RULE}; border-radius: 8px; padding: 6px;
    font-size: 13px; selection-background-color: {ACCENT}; selection-color: #ffffff; }}
QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QPlainTextEdit#console {{ background: #fbfcfd; border: 1px solid {LINE}; border-radius: 8px;
    font-family: "Consolas", monospace; font-size: 11.5px; color: {INK}; padding: 8px; }}
QProgressBar {{ border: none; background: #e9edf0; border-radius: 3px; height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QScrollArea {{ border: none; background: transparent; }}
QStatusBar {{ background: #ffffff; border-top: 1px solid {LINE}; color: {MUTED}; font-size: 11.5px; }}
QToolTip {{ background: {INK}; color: #ffffff; border: none; padding: 6px 8px; font-size: 12px; }}
"""


def badge_css(kind: str) -> str:
    fg, bg = BADGE.get(kind, BADGE["neutral"])
    return (
        f"color: {fg}; background: {bg}; border-radius: 10px; padding: 3px 12px; font-size: 11.5px; font-weight: 500;"
    )
