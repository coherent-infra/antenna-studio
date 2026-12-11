"""User settings.

Priority, highest first: explicit overrides (CLI options) → ``ANTENNA_STUDIO_*`` environment
variables (nested with ``__``, e.g. ``ANTENNA_STUDIO_AEDT__VERSION=2024.2``) → ``config.toml`` in
the user config folder → built-in defaults.
"""

from __future__ import annotations

import tomllib
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from antenna_studio.config import paths
from antenna_studio.core.models import MaterialOptions

_CONFIG_PATH: ContextVar[Path | None] = ContextVar("antenna_studio_config_path", default=None)


class AedtSettings(BaseModel):
    version: str | None = Field(None, description="AEDT version to use, e.g. '2024.2'; newest when empty")
    root: Path | None = Field(None, description="folder containing ansysedt(.exe); overrides discovery")
    student: bool | None = Field(None, description="force (true) or refuse (false) the Student edition")
    non_graphical: bool = Field(False, description="run AEDT without its window (servers, clusters)")


class ProjectSettings(BaseModel):
    dir: Path = Field(default_factory=paths.default_projects_dir)
    min_free_gb: float = Field(3.0, ge=0)


class AssistantSettings(BaseModel):
    provider: str = Field("anthropic", description="anthropic, openai, gemini or openai-compatible")
    model: str | None = Field(None, description="model id; the provider's default when empty")
    base_url: str | None = Field(None, description="endpoint URL, for openai-compatible providers")


class ReportSettings(BaseModel):
    open_browser: bool = True


class UpdateSettings(BaseModel):
    check: bool = Field(True, description="the desktop app asks GitHub at start whether a newer version is out")


class _TomlSource(PydanticBaseSettingsSource):
    def __init__(self, settings_cls: type[BaseSettings], path: Path | None) -> None:
        super().__init__(settings_cls)
        self.path = path

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:  # pragma: no cover
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        if self.path is None or not self.path.is_file():
            return {}
        with self.path.open("rb") as fh:
            return tomllib.load(fh)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ANTENNA_STUDIO_", env_nested_delimiter="__", extra="ignore")

    aedt: AedtSettings = AedtSettings()
    projects: ProjectSettings = ProjectSettings()
    reports: ReportSettings = ReportSettings()
    assistant: AssistantSettings = AssistantSettings()
    materials: MaterialOptions = MaterialOptions()  # the default for every run; CLI options override it
    updates: UpdateSettings = UpdateSettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return init_settings, env_settings, _TomlSource(settings_cls, _CONFIG_PATH.get())


def load_settings(config_file: Path | None = None, **overrides: Any) -> Settings:
    """Read the settings. ``config_file`` defaults to the per-user ``config.toml``."""
    token = _CONFIG_PATH.set(config_file if config_file is not None else paths.config_file())
    try:
        return Settings(**overrides)
    finally:
        _CONFIG_PATH.reset(token)


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    text = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def save_settings(settings: Settings, config_file: Path | None = None) -> Path:
    """Write ``settings`` to ``config.toml`` (the per-user one by default). Unset values are left out,
    so they keep following the defaults."""
    path = config_file if config_file is not None else paths.config_file()
    lines = ["# Antenna Studio settings (see README: Configuration)"]
    for section, model in settings:
        if not isinstance(model, BaseModel):
            continue
        items = [(k, v) for k, v in model.model_dump().items() if v is not None]
        if not items:
            continue
        lines += ["", f"[{section}]"]
        lines += [f"{k} = {_toml_value(v)}" for k, v in items]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
