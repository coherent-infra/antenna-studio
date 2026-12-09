"""Find the Ansys Electronics Desktop installations on this machine.

Sources, in order:

1. an explicit folder (setting ``aedt.root`` / ``ANTENNA_STUDIO_AEDT__ROOT``), for unusual
   installs such as shared cluster software trees;
2. the environment variables the Ansys installer sets: ``ANSYSEM_ROOT<yyr>`` (commercial) and
   ``ANSYSEMSV_ROOT<yyr>`` (Student), e.g. ``ANSYSEM_ROOT242`` → 2024 R2;
3. the default install folders on Windows and Linux.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from antenna_studio.core.errors import SolverNotFoundError

_ENV_RE = re.compile(r"^ANSYSEM(SV)?_ROOT(\d{3})$")
_DIR_RE = re.compile(r"(?:^|[\\/])v(\d{3})(?:[\\/]|$)", re.IGNORECASE)
_OLD_DIR_RE = re.compile(r"AnsysEM(\d{2})\.(\d)", re.IGNORECASE)  # AEDT 2021 R2 and older

WINDOWS_PATTERNS = (
    r"C:\Program Files\ANSYS Inc\v*\AnsysEM",
    r"C:\Program Files\ANSYS Inc\ANSYS Student\v*\AnsysEM",
    r"C:\Program Files\AnsysEM\v*\Win64",
    r"C:\Program Files\AnsysEM\AnsysEM*\Win64",
)
LINUX_PATTERNS = (
    "/ansys_inc/v*/AnsysEM",
    "/usr/ansys_inc/v*/AnsysEM",
    "/opt/AnsysEM/v*/Linux64",
    "/opt/ansys_inc/v*/AnsysEM",
    "~/ansys_inc/v*/AnsysEM",
    "~/AnsysEM/v*/Linux64",
)


@dataclass(frozen=True)
class AedtInstall:
    version: str  # "2024.2" (or "unknown" for an explicit folder without a version in its path)
    root: Path
    student: bool
    source: str

    @property
    def release(self) -> str:
        """Ansys marketing name, e.g. '2024 R2'."""
        if self.version == "unknown":
            return "unknown release"
        year, minor = self.version.split(".")
        return f"{year} R{minor}" + (" Student" if self.student else "")

    @property
    def version_tuple(self) -> tuple[int, int]:
        if self.version == "unknown":
            return (0, 0)
        year, minor = self.version.split(".")
        return int(year), int(minor)

    @property
    def env_var(self) -> str | None:
        """The variable AEDT's installer sets for this install (``ANSYSEM_ROOT252``), which PyAEDT reads."""
        if self.version == "unknown":
            return None
        year, minor = self.version.split(".")
        return f"ANSYSEM{'SV' if self.student else ''}_ROOT{year[-2:]}{minor}"

    @property
    def executable(self) -> Path | None:
        names = ("ansysedtsv", "ansysedt") if self.student else ("ansysedt", "ansysedtsv")
        for name in names:
            for exe in (self.root / f"{name}.exe", self.root / name):
                if exe.is_file():
                    return exe
        return None


def code_to_version(code: str) -> str:
    """'242' → '2024.2'."""
    return f"20{code[:2]}.{code[2]}"


def normalise_version(text: str) -> str:
    """Accept '2024.2', '2024 R2', '2024R2', '24.2', '24R2', '242', 'v242' and return '2024.2'."""
    t = text.strip().lower().replace(" ", "").lstrip("v")
    m = re.fullmatch(r"(?:20)?(\d{2})(?:\.|r)?(\d)(?:sv|student)?", t)
    if not m:
        raise ValueError(f"cannot read the AEDT version {text!r}; use e.g. 2024.2 or 2024R2")
    return f"20{m.group(1)}.{m.group(2)}"


def version_from_path(path: Path) -> str:
    s = str(path)
    m = _DIR_RE.search(s)
    if m:
        return code_to_version(m.group(1))
    m = _OLD_DIR_RE.search(s)
    if m:
        return f"20{m.group(1)}.{m.group(2)}"
    return "unknown"


def _from_env(env: Mapping[str, str]) -> Iterable[AedtInstall]:
    for name, value in env.items():
        m = _ENV_RE.match(name.upper())
        if m and value:
            yield AedtInstall(code_to_version(m.group(2)), Path(value), bool(m.group(1)), f"env {name}")


def _from_folders(patterns: Iterable[str]) -> Iterable[AedtInstall]:
    for pattern in patterns:
        p = Path(os.path.expanduser(pattern))
        anchor = Path(p.anchor) if p.anchor else Path(".")
        rel = str(p.relative_to(p.anchor)) if p.anchor else str(p)
        try:
            matches = sorted(anchor.glob(rel.replace("\\", "/")))
        except (OSError, ValueError):
            continue
        for folder in matches:
            if folder.is_dir():
                student = "student" in str(folder).lower()
                yield AedtInstall(version_from_path(folder), folder, student, "install folder")


def find_installs(
    env: Mapping[str, str] | None = None,
    explicit_root: Path | None = None,
    patterns: Iterable[str] | None = None,
) -> list[AedtInstall]:
    """All installations found, newest first; commercial before Student for the same version."""
    env = os.environ if env is None else env
    if patterns is None:
        patterns = WINDOWS_PATTERNS if sys.platform == "win32" else LINUX_PATTERNS
    found: list[AedtInstall] = []
    if explicit_root is not None:
        root = Path(explicit_root)
        found.append(AedtInstall(version_from_path(root), root, "student" in str(root).lower(), "setting aedt.root"))
    found += list(_from_env(env))
    found += list(_from_folders(patterns))

    unique: dict[tuple[str, bool, str], AedtInstall] = {}
    for inst in found:
        try:
            key_path = str(inst.root.resolve()).lower()
        except OSError:
            key_path = str(inst.root).lower()
        unique.setdefault((inst.version, inst.student, key_path), inst)
    explicit = [i for i in unique.values() if i.source == "setting aedt.root"]
    rest = sorted(
        (i for i in unique.values() if i.source != "setting aedt.root"),
        key=lambda i: (i.version_tuple, not i.student),
        reverse=True,
    )
    return explicit + rest


def select_install(installs: list[AedtInstall], version: str | None = None, student: bool | None = None) -> AedtInstall:
    """Pick one installation. With no version: the explicit folder if set, else the newest."""
    if not installs:
        raise SolverNotFoundError(
            "No Ansys Electronics Desktop installation was found. Install AEDT (commercial or Student), "
            "or point the setting aedt.root (env ANTENNA_STUDIO_AEDT__ROOT) at the folder containing ansysedt."
        )
    pool = installs if student is None else [i for i in installs if i.student == student]
    if version is not None:
        wanted = normalise_version(version)
        pool = [i for i in pool if i.version == wanted]
        if not pool:
            have = ", ".join(i.release for i in installs)
            raise SolverNotFoundError(f"AEDT {wanted} is not installed (found: {have}).")
    if not pool:
        raise SolverNotFoundError("No installation matches the Student/commercial choice in the settings.")
    return pool[0]
