"""The Windows installer's settings (``[tool.briefcase]`` in pyproject.toml) stay in step with the package."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import antenna_studio

ROOT = Path(__file__).resolve().parents[2]


def _pyproject() -> dict[str, Any]:
    with open(ROOT / "pyproject.toml", "rb") as f:
        return tomllib.load(f)


def test_the_installer_version_is_the_package_version() -> None:
    assert _pyproject()["tool"]["briefcase"]["version"] == antenna_studio.__version__


def test_the_installer_bundles_the_gui_aedt_and_ai_extras() -> None:
    data = _pyproject()
    extras = data["project"]["optional-dependencies"]
    app = data["tool"]["briefcase"]["app"]["antenna_studio_app"]
    assert app["requires"] == extras["gui"] + extras["aedt"] + extras["ai"]


def test_the_installer_sources_launcher_and_icon_exist() -> None:
    app = _pyproject()["tool"]["briefcase"]["app"]["antenna_studio_app"]
    for src in app["sources"]:
        assert (ROOT / src / "__init__.py").is_file(), src
    launcher = (ROOT / "packaging/windows/antenna_studio_app/__main__.py").read_text(encoding="utf-8")
    assert "freeze_support()" in launcher  # runs start as child processes of the app itself
    assert launcher.index("freeze_support()") < launcher.index("from antenna_studio.gui.app import main")
    assert (ROOT / (app["icon"] + ".ico")).is_file()
    assert (ROOT / "src/antenna_studio/assets/icons/app.png").is_file()
