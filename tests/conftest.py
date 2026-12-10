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
