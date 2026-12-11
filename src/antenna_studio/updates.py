"""Is a newer Antenna Studio released?

One anonymous request to GitHub's public API for the latest release. It carries no personal data,
only a generic user agent with this version. Any failure (offline, a proxy, GitHub's rate limit)
means "no news": checking never gets in the way of the app.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from dataclasses import dataclass

import antenna_studio

REPO = "coherent-infra/antenna-studio"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOAD_PAGE = "https://coherent-infra.github.io/antenna-studio/download/"


@dataclass(frozen=True)
class Release:
    version: str
    page: str  # the release's notes and downloads
    installer: str | None  # the Windows installer's download link, when attached


def parse_version(text: str) -> tuple[int, ...] | None:
    """``v1.2.3`` or ``1.2.3`` as ``(1, 2, 3)``; None for anything else (a pre-release included)."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    if a is None or b is None:
        return False
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def installed_app() -> bool:
    """True in the Windows installer's app (its launcher marks it as bundled)."""
    return bool(getattr(sys, "frozen", False))


def how_to_update() -> str:
    if installed_app():
        return "Download the new installer and run it; it replaces this version."
    return "Update with: pip install -U antenna-studio"


def latest_release(timeout: float = 6.0) -> Release | None:
    """The latest published release, or None when it cannot be read."""
    req = urllib.request.Request(
        LATEST_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"antenna-studio/{antenna_studio.__version__}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:  # offline, proxy, rate limit, bad JSON: no news
        return None
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    if parse_version(tag) is None:
        return None
    installer = next(
        (
            str(a.get("browser_download_url"))
            for a in data.get("assets") or []
            if isinstance(a, dict) and str(a.get("name", "")).endswith(".msi")
        ),
        None,
    )
    return Release(tag.lstrip("v"), str(data.get("html_url") or RELEASES_PAGE), installer)


def check_for_update(current: str | None = None, timeout: float = 6.0) -> Release | None:
    """The latest release if it is newer than ``current`` (this version by default), else None."""
    rel = latest_release(timeout)
    if rel is None or not is_newer(rel.version, current or antenna_studio.__version__):
        return None
    return rel
