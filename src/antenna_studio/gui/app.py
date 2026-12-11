"""Desktop application entry point (``antenna-studio gui`` or ``antenna-studio-gui``)."""

from __future__ import annotations

import sys
from typing import Any


def create_app(argv: list[str] | None = None) -> Any:
    """The QApplication with Antenna Studio's fonts and style (created once, reused if it exists)."""
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtWidgets import QApplication

    from antenna_studio.assets import icons_dir, register_qt
    from antenna_studio.gui.theme import FALLBACK_FONTS, stylesheet

    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Antenna Studio")
    app.setWindowIcon(QIcon(str(icons_dir() / "app.png")))
    family = register_qt()
    font = QFont(family, 10)
    font.setFamilies([family, *FALLBACK_FONTS])  # Poppins has no Greek: εr, tan δ, Ω come from the next font
    app.setFont(font)
    app.setStyleSheet(stylesheet(family))
    return app


def main() -> None:
    try:
        import PySide6  # noqa: F401
    except ImportError:
        sys.stderr.write('The desktop app needs the optional "gui" extra: pip install "antenna-studio[gui]"\n')
        raise SystemExit(2) from None
    from antenna_studio.gui.main_window import MainWindow

    app = create_app()
    window = MainWindow()
    window.show_fitted()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
