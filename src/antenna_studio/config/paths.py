"""Per-OS folders.

Projects default to ``~/AntennaStudio/projects`` rather than *Documents*: on many Windows PCs
Documents is synced by OneDrive, and sync or antivirus locks on ``.aedtresults`` break solves
(a plain local folder avoids them).
"""

from __future__ import annotations

from pathlib import Path

from platformdirs import user_config_path, user_log_path

APP = "antenna-studio"


def config_dir() -> Path:
    return user_config_path(APP, appauthor=False)


def config_file() -> Path:
    return config_dir() / "config.toml"


def log_dir() -> Path:
    return user_log_path(APP, appauthor=False)


def default_projects_dir() -> Path:
    return Path.home() / "AntennaStudio" / "projects"
