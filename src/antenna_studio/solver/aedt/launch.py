"""Open a run's HFSS project in the AEDT desktop, for the user to look at and edit.

Every build, solve and tune saves its project (with the solved results) in the run folder. This
starts AEDT's own program with that project, on its own: it does not go through PyAEDT, and it
keeps running after Antenna Studio closes.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from antenna_studio.core.errors import AntennaStudioError
from antenna_studio.solver.aedt.discovery import AedtInstall
from antenna_studio.utils.system import running_aedt_pids

if TYPE_CHECKING:
    from antenna_studio.config.settings import Settings


class OpenProjectError(AntennaStudioError):
    """The project cannot be opened in AEDT."""


@dataclass(frozen=True)
class Opened:
    project: Path
    install: AedtInstall
    pid: int


def find_project(path: str | Path) -> Path:
    """The ``.aedt`` project of ``path``: a run folder, its ``result.json``, or the project itself."""
    p = Path(path).expanduser().resolve()
    if p.is_file() and p.suffix.lower() == ".aedt":
        return p
    folder = p.parent if p.name == "result.json" else p
    if not folder.is_dir():
        raise OpenProjectError(f"no run folder or .aedt project at {p}")
    result = folder / "result.json"
    if result.is_file():
        try:
            recorded = json.loads(result.read_text(encoding="utf-8")).get("project")
        except (OSError, json.JSONDecodeError):
            recorded = None
        if recorded:
            # the folder may have moved since the run: look for the project by name next to result.json
            here = folder / Path(recorded).name
            if here.is_file():
                return here
    projects = sorted(folder.glob("*.aedt"))
    if len(projects) == 1:
        return projects[0]
    if not projects:
        raise OpenProjectError(f"{folder} holds no HFSS project (.aedt); was the run cancelled before it was built?")
    raise OpenProjectError(f"{folder} holds several projects; give the .aedt file to open")


def latest_run(projects_dir: Path) -> Path:
    """The newest run folder (one with a result.json) in the projects folder."""
    runs = sorted(projects_dir.glob("*/result.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not runs:
        raise OpenProjectError(f"no runs in {projects_dir}")
    return runs[0].parent


# Run by AEDT at start-up (-RunScript; AEDT stays open afterwards). Opening a project from the
# command line only lists it in the Project Manager; this also shows its design, zoomed to fit.
# Written for both of AEDT's script engines (IronPython 2.7 and CPython).
_SHOW_DESIGN = """\
project = oDesktop.OpenProject({project!r})
try:
    designs = list(project.GetTopDesignList())
    if designs:
        name = designs[0].split(";")[-1]
        project.SetActiveDesign(name)
        design = project.GetActiveDesign()
        editor = design.SetActiveEditor("3D Modeler")
        editor.FitAll()
except Exception as e:
    oDesktop.AddMessage("", "", 1, "Antenna Studio could not show the design: " + str(e))
"""


def show_design_script(project: Path) -> Path:
    """A start-up script that opens ``project`` and shows its first design (see ``_SHOW_DESIGN``)."""
    fd, name = tempfile.mkstemp(prefix="antenna_studio_open_", suffix=".py")
    with open(fd, "w", encoding="utf-8") as f:
        f.write(_SHOW_DESIGN.format(project=project.as_posix()))
    return Path(name)


def open_in_aedt(project: Path, install: AedtInstall) -> Opened:
    """Start the AEDT desktop of ``install`` with ``project``; returns at once.

    Refuses when the project is locked by a running AEDT (it is open already, for example in the
    window a graphical run left open): a second AEDT would only open it read-only.
    """
    exe = install.executable
    if exe is None:
        raise OpenProjectError(f"no AEDT program (ansysedt) in {install.root}")
    lock = project.with_name(project.name + ".lock")
    if lock.exists() and running_aedt_pids():
        raise OpenProjectError(
            f"{project.name} is open in an AEDT already (it is locked): switch to that AEDT window. "
            f"If no AEDT shows it, close AEDT and try again."
        )
    kwargs: dict[str, object] = {"cwd": str(project.parent), "close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(
        [str(exe), "-RunScript", str(show_design_script(project))],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **kwargs,  # type: ignore[call-overload]
    )
    return Opened(project, install, proc.pid)


def open_run(target: str | Path, settings: Settings) -> Opened:
    """Open the project of ``target`` (a run folder or an .aedt) in the AEDT the settings choose."""
    from antenna_studio.solver.aedt import discovery

    project = find_project(target)
    installs = discovery.find_installs(explicit_root=settings.aedt.root)
    install = discovery.select_install(installs, settings.aedt.version, settings.aedt.student)
    return open_in_aedt(project, install)
