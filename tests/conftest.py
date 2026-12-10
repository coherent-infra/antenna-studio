"""Shared test configuration. Tests marked `aedt` need a licensed AEDT install: `pytest -m aedt`."""

import os
import re

import pytest

_AEDT_ENV = re.compile(r"^ANSYSEM(SV)?_ROOT\d+$")


@pytest.fixture(autouse=True)
def _hide_installed_aedt(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests must not see the AEDT installed on the machine running them.

    AEDT's installer sets ANSYSEM(SV)_ROOT<version> system-wide; left visible, discovery tests
    would find the real install. Tests marked ``aedt`` use the real install and keep them.
    """
    if request.node.get_closest_marker("aedt"):
        return
    for name in [n for n in os.environ if _AEDT_ENV.match(n)]:
        monkeypatch.delenv(name)


@pytest.fixture
def sketch_antenna(monkeypatch: pytest.MonkeyPatch) -> object:
    """Registers a synthesis-only antenna (no solver model) for one test, like a third-party plug-in."""
    from fakes import SketchAntenna  # tests/unit is on sys.path once a test module there is imported

    from antenna_studio.core import registry

    d = SketchAntenna()
    monkeypatch.setitem(registry._load(), d.key, d)
    return d
