"""Open, attach to and release an AEDT/HFSS session through the compatibility shim.

This module provides the session lifecycle. Geometry, ports, setups and result reading are on
the roadmap (docs/roadmap.md).
"""

from __future__ import annotations

import logging
import os
from collections.abc import MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from antenna_studio.core.errors import SolverError
from antenna_studio.solver.aedt import compat
from antenna_studio.solver.aedt.discovery import AedtInstall
from antenna_studio.utils.system import running_aedt_pids

log = logging.getLogger(__name__)


def expose_install(install: AedtInstall, env: MutableMapping[str, str] | None = None) -> None:
    """Make sure PyAEDT can see ``install``.

    PyAEDT only looks for AEDT through the installer's environment variable. It is missing when
    AEDT was found by folder scan or set with ``aedt.root``, and in shells started before AEDT was
    installed. Set it for this process (never for the system) when it is absent.
    """
    env = os.environ if env is None else env
    var = install.env_var
    if var and not env.get(var):
        env[var] = str(install.root)
        log.info("set %s=%s for this session so PyAEDT can find AEDT", var, install.root)


@dataclass(frozen=True)
class SessionOptions:
    non_graphical: bool = False
    new_desktop: bool = True
    solution_type: str | None = "Modal"  # None: keep the solution type of an existing design


class AedtSession:
    """Owns one PyAEDT ``Hfss`` object.

    Use as a context manager. On exit the desktop is released; in non-graphical mode it is also
    closed (nobody can look at it), in graphical mode it stays open for the user.
    """

    def __init__(
        self,
        install: AedtInstall,
        options: SessionOptions | None = None,
        backend: compat.Backend | None = None,
        hfss_class: type | None = None,
    ) -> None:
        self.install = install
        self.options = options or SessionOptions()
        self.backend = backend or compat.require_backend()
        self._hfss_class = hfss_class
        self.hfss: Any = None

    # ------------------------------------------------------------------
    def _cls(self) -> type:
        if self._hfss_class is None:
            self._hfss_class = compat.load_hfss_class(self.backend)
        return self._hfss_class

    def _version_arg(self) -> str | None:
        return None if self.install.version == "unknown" else self.install.version

    def open(self, project: str | Path | None, design: str | None) -> Any:
        """Create or open ``project`` (a name or an .aedt path) and ``design``."""
        for issue in compat.compatibility_issues(self.backend, self.install):
            log.warning(issue)
        busy = running_aedt_pids()
        if busy and self.options.new_desktop:
            log.info(
                "%d AEDT process(es) already running; close old sessions if the solver reports locked files.",
                len(busy),
            )
        cls = self._cls()
        kwargs = compat.map_kwargs(
            cls,
            project=str(project) if project is not None else None,
            design=design,
            solution_type=self.options.solution_type,
            version=self._version_arg(),
            non_graphical=self.options.non_graphical,
            new_desktop=self.options.new_desktop,
            student_version=self.install.student or None,
        )
        log.debug("opening HFSS with %s", kwargs)
        expose_install(self.install)
        try:
            self.hfss = cls(**kwargs)
        except Exception as e:  # PyAEDT raises many types; report one clear error
            hint = (
                " An AEDT from an earlier run is still open: close its window (or end it in Task Manager) and try "
                "again. The Student edition runs one AEDT at a time; set aedt.non_graphical to have runs close AEDT "
                "when they finish."
                if busy
                else ""
            )
            raise SolverError(f"could not start AEDT {self.install.release} at {self.install.root}: {e}.{hint}") from e
        return self.hfss

    def attach_active(self) -> Any:
        """Attach to the project and design currently active in a running AEDT window."""
        cls = self._cls()
        expose_install(self.install)
        kwargs = compat.map_kwargs(
            cls,
            version=self._version_arg(),
            non_graphical=False,
            new_desktop=False,
            student_version=self.install.student or None,
        )
        self.hfss = cls(**kwargs)
        return self.hfss

    def save(self) -> None:
        """Save the project, including solved results."""
        if self.hfss is not None:
            self.hfss.save_project()

    def release(
        self,
        close_projects: bool | None = None,
        close_desktop: bool | None = None,
        save: bool = True,
    ) -> None:
        """Hand the desktop back. Projects are saved first when they are about to be closed.

        AEDT discards unsaved solutions when a project is closed, so an unattended (non-graphical)
        solve would otherwise lose its results on release.
        """
        if self.hfss is None:
            return
        closing = self.options.non_graphical
        kwargs = {
            "close_projects": closing if close_projects is None else close_projects,
            "close_desktop": closing if close_desktop is None else close_desktop,
        }
        try:
            if save and kwargs["close_projects"]:
                try:
                    self.save()
                except Exception:  # never leave AEDT running because a save failed
                    log.exception("saving the project before release failed; results may be lost")
            accepted = compat.accepted_kwargs(self.hfss.release_desktop)
            if accepted is not None:
                kwargs = {k: v for k, v in kwargs.items() if k in accepted}
            self.hfss.release_desktop(**kwargs)
        finally:
            self.hfss = None

    def __enter__(self) -> AedtSession:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()
