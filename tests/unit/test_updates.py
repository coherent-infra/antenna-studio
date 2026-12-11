"""The new-version check: version comparison and reading GitHub's latest release, offline."""

from __future__ import annotations

import io
import json
import sys
from typing import Any

import pytest

from antenna_studio import updates


@pytest.mark.parametrize(
    ("latest", "current", "newer"),
    [
        ("v0.4.0", "0.3.0", True),
        ("0.3.1", "0.3.0", True),
        ("1.0", "0.9.9", True),
        ("v0.3.0", "0.3.0", False),
        ("0.3", "0.3.0", False),
        ("0.2.9", "0.3.0", False),
        ("v1.0.0rc1", "0.3.0", False),  # pre-releases are never offered
        ("nonsense", "0.3.0", False),
    ],
)
def test_is_newer(latest: str, current: str, newer: bool) -> None:
    assert updates.is_newer(latest, current) is newer


def _serve(monkeypatch: pytest.MonkeyPatch, payload: Any) -> list[Any]:
    seen: list[Any] = []

    def urlopen(req: Any, timeout: float) -> Any:
        seen.append(req)
        if isinstance(payload, Exception):
            raise payload
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    return seen


RELEASE = {
    "tag_name": "v9.1.0",
    "html_url": "https://github.com/coherent-infra/antenna-studio/releases/tag/v9.1.0",
    "assets": [
        {"name": "notes.txt", "browser_download_url": "https://example.invalid/notes.txt"},
        {"name": "antenna-studio-9.1.0-windows.msi", "browser_download_url": "https://example.invalid/a.msi"},
    ],
}


def test_reads_the_latest_release_and_its_installer(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _serve(monkeypatch, RELEASE)
    rel = updates.check_for_update("0.3.0")
    assert rel == updates.Release("9.1.0", RELEASE["html_url"], "https://example.invalid/a.msi")
    req = seen[0]
    assert req.full_url == updates.LATEST_API
    assert req.get_header("User-agent").startswith("antenna-studio/")  # nothing about the user


def test_no_news_when_current_or_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, RELEASE)
    assert updates.check_for_update("9.1.0") is None
    _serve(monkeypatch, OSError("offline"))
    assert updates.check_for_update("0.3.0") is None
    _serve(monkeypatch, {"message": "API rate limit exceeded"})
    assert updates.check_for_update("0.3.0") is None
    _serve(monkeypatch, {**RELEASE, "prerelease": True})
    assert updates.check_for_update("0.3.0") is None


def test_advice_depends_on_how_it_was_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert "pip install -U antenna-studio" in updates.how_to_update()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert "installer" in updates.how_to_update()
