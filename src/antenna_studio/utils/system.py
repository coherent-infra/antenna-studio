"""Machine checks: running AEDT processes and free disk space."""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from antenna_studio.core.errors import InsufficientDiskSpaceError

log = logging.getLogger(__name__)

# Windows and Linux names of the AEDT desktop (commercial and Student).
AEDT_PROCESS_NAMES = frozenset({"ansysedt.exe", "ansysedtsv.exe", "ansysedt", "ansysedtsv"})


def running_aedt_pids() -> list[int]:
    """PIDs of running AEDT desktops; empty if they cannot be listed."""
    try:
        import psutil
    except ImportError:  # pragma: no cover
        return []
    pids = []
    for p in psutil.process_iter(["name", "pid"]):
        name = (p.info.get("name") or "").lower()
        if name in AEDT_PROCESS_NAMES:
            pids.append(int(p.info["pid"]))
    return pids


@dataclass(frozen=True)
class DiskStatus:
    label: str
    path: Path
    free_gb: float


def _existing_parent(path: Path) -> Path | None:
    probe = path
    while not probe.exists():
        if probe.parent == probe:
            return None
        probe = probe.parent
    return probe


def disk_status(projects_dir: Path) -> list[DiskStatus]:
    """Free space on the drives that hold the projects folder and the temp folder (one entry per drive)."""
    out: list[DiskStatus] = []
    seen: set[str] = set()
    for label, path in (("projects", projects_dir), ("temp", Path(tempfile.gettempdir()))):
        probe = _existing_parent(path.expanduser().resolve())
        if probe is None:
            continue
        drive = probe.drive or probe.anchor or "/"
        try:
            usage = shutil.disk_usage(probe)
        except OSError:
            continue
        if drive in seen:
            continue
        seen.add(drive)
        out.append(DiskStatus(label, path, usage.free / 1e9))
    return out


def check_disk_space(projects_dir: Path, min_free_gb: float) -> list[str]:
    """Raise if any drive has less than ``min_free_gb``; return warnings below twice that."""
    warnings = []
    for st in disk_status(projects_dir):
        msg = (
            f"only {st.free_gb:.1f} GB free for the {st.label} folder ({st.path}); HFSS needs several GB "
            "for meshes and sweep results. Delete old project folders (.aedt + .aedtresults) and temp files."
        )
        if st.free_gb < min_free_gb:
            raise InsufficientDiskSpaceError("Not enough disk space to run HFSS: " + msg)
        if st.free_gb < 2 * min_free_gb:
            warnings.append("Disk space is low: " + msg)
    return warnings
