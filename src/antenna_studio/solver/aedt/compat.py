"""One way to call PyAEDT, whichever version is installed.

PyAEDT is published on PyPI as ``pyaedt``. Its API exists in two forms:

* **current** (pyaedt 0.10 and later, imported as ``ansys.aedt.core``): maintained, needs AEDT
  2022 R2 or newer. Release 0.18 onwards supports Python 3.10+; 1.11 onwards needs Python 3.12+.
* **older** (pyaedt 0.6-0.8, imported as ``pyaedt``): the only option for AEDT 2022 R1, Windows only.

Between the two, keyword names changed (``projectname`` → ``project``, ``specified_version`` →
``version``, ``new_desktop_session`` → ``new_desktop`` ...). Instead of guessing from version
numbers, the shim reads the real signature of the installed class and uses the names it accepts.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import sys
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as dist_version
from typing import Any

from antenna_studio.core.errors import SolverNotFoundError
from antenna_studio.solver.aedt.discovery import AedtInstall

DIST = "pyaedt"
MODERN = "pyaedt (ansys.aedt.core)"
OLDER = "pyaedt (older API)"
MIN_GRPC_AEDT = (2022, 2)  # first AEDT with the gRPC API used by the current PyAEDT and on Linux

# canonical name -> accepted spellings, newest first
ALIASES: dict[str, tuple[str, ...]] = {
    "project": ("project", "projectname"),
    "design": ("design", "designname"),
    "solution_type": ("solution_type",),
    "version": ("version", "specified_version"),
    "non_graphical": ("non_graphical",),
    "new_desktop": ("new_desktop", "new_desktop_session"),
    "close_on_exit": ("close_on_exit",),
    "student_version": ("student_version",),
}


@dataclass(frozen=True)
class Backend:
    name: str  # MODERN or OLDER
    version: str
    module: str  # import path

    @property
    def version_tuple(self) -> tuple[int, ...]:
        parts = []
        for p in self.version.split(".")[:3]:
            digits = "".join(ch for ch in p if ch.isdigit())
            parts.append(int(digits) if digits else 0)
        return tuple(parts)


def _has_module(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ModuleNotFoundError, ValueError):
        return False


def _dist_version() -> str:
    try:
        return dist_version(DIST)
    except PackageNotFoundError:
        return "unknown"


def detect_backend() -> Backend | None:
    """The PyAEDT API that is installed, found without importing it (importing it is slow)."""
    if _has_module("ansys.aedt.core"):
        return Backend(MODERN, _dist_version(), "ansys.aedt.core")
    if _has_module("pyaedt"):
        return Backend(OLDER, _dist_version(), "pyaedt")
    return None


def require_backend() -> Backend:
    b = detect_backend()
    if b is None:
        raise SolverNotFoundError(
            'PyAEDT is not installed. Run: pip install "antenna-studio[aedt]" '
            '(or "antenna-studio[aedt-2022r1]" for AEDT 2022 R1).'
        )
    return b


def load_hfss_class(backend: Backend) -> type:
    hfss: type = importlib.import_module(backend.module).Hfss
    return hfss


def accepted_kwargs(func: Callable[..., Any]) -> set[str] | None:
    """Parameter names of ``func``; None if it takes ``**kwargs`` and anything goes."""
    sig = inspect.signature(func)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        return None
    return set(sig.parameters)


def map_kwargs(func: Callable[..., Any], **canonical: Any) -> dict[str, Any]:
    """Translate canonical keyword names into the spelling ``func`` accepts. ``None`` values are dropped."""
    accepted = accepted_kwargs(func)
    out: dict[str, Any] = {}
    for name, value in canonical.items():
        if value is None:
            continue
        spellings = ALIASES.get(name, (name,))
        if accepted is None:
            out[spellings[0]] = value
            continue
        for s in spellings:
            if s in accepted:
                out[s] = value
                break
        else:
            raise TypeError(f"{getattr(func, '__qualname__', func)} accepts none of {spellings}")
    return out


def compatibility_issues(backend: Backend | None, install: AedtInstall, platform: str | None = None) -> list[str]:
    """Reasons this backend + installation pair will not work, or is untested. Empty when fine."""
    platform = platform or sys.platform
    issues: list[str] = []
    grpc_ok = install.version == "unknown" or install.version_tuple >= MIN_GRPC_AEDT
    if not platform.startswith("win") and not grpc_ok:
        issues.append(f"AEDT {install.release} has no gRPC API, so it cannot be driven from Python on Linux.")
    if backend is None:
        issues.append("PyAEDT is not installed.")
    elif backend.name == MODERN and not grpc_ok:
        issues.append(
            f"the current PyAEDT needs AEDT 2022 R2 or newer; for {install.release} install the older API: "
            'pip install "antenna-studio[aedt-2022r1]".'
        )
    elif backend.name == OLDER and install.version_tuple > (2022, 2):
        issues.append(
            f"pyaedt {backend.version} predates AEDT {install.release}; install the current PyAEDT: "
            'pip install "antenna-studio[aedt]".'
        )
    return issues
