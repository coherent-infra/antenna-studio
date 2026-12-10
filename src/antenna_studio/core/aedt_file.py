"""Read an HFSS project file (.aedt) without HFSS: its designs, variables, setups and ports.

An .aedt file is plain text. Variables appear as ``VariableProp('name', 'UD', '', 'value')``;
project variables start with ``$``. This reader is for listing what a project holds before a run
(``antenna-studio tune-project --list``); HFSS itself reads the project for the run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

LENGTH_UNITS = ("mm", "cm", "m", "um", "nm", "mil", "in", "meter")
UNITS = (*LENGTH_UNITS, "deg", "rad", "")
_NUM_UNIT = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([A-Za-z]*)\s*$")
_VAR = re.compile(r"VariableProp\('([^']+)',\s*'[^']*',\s*'[^']*',\s*'([^']*)'")


def split_value(text: str) -> tuple[float, str] | None:
    """'12.5mm' -> (12.5, 'mm'); '4.4' -> (4.4, ''). An expression ('W/2 + 1mm') -> None."""
    m = _NUM_UNIT.match(str(text))
    if not m or m.group(2) not in UNITS:
        return None
    return float(m.group(1)), m.group(2)


@dataclass
class DesignInfo:
    name: str
    solution: str = ""
    variables: dict[str, str] = field(default_factory=dict)
    setups: list[str] = field(default_factory=list)
    ports: list[str] = field(default_factory=list)


@dataclass
class ProjectInfo:
    path: Path
    variables: dict[str, str] = field(default_factory=dict)  # project variables ($name)
    designs: list[DesignInfo] = field(default_factory=list)

    def design(self, name: str | None) -> DesignInfo | None:
        if name is None:
            return self.designs[0] if self.designs else None
        return next((d for d in self.designs if d.name == name), None)


def _named_before(block: str, pattern: str) -> list[str]:
    """Names of the ``$begin '<name>'`` blocks that contain a match of ``pattern``."""
    names: list[str] = []
    for m in re.finditer(pattern, block):
        b = block.rfind("$begin '", 0, m.start())
        if b >= 0:
            n = block[b + 8 : block.find("'", b + 8)]
            if n not in names:
                names.append(n)
    return names


def read_project(path: str | Path) -> ProjectInfo:
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    starts = [m.start() for m in re.finditer(r"\$begin 'HFSSModel'", text)]
    head = text[: starts[0]] if starts else text
    info = ProjectInfo(p, {n: v for n, v in _VAR.findall(head) if n.startswith("$")})
    for i, s in enumerate(starts):
        block = text[s : starts[i + 1] if i + 1 < len(starts) else len(text)]
        name = re.search(r"\n\s*Name='([^']+)'", block)
        sol = re.search(r"SolutionType='([^']+)'", block)
        dvars: dict[str, str] = {}
        for n, v in _VAR.findall(block):
            if not n.startswith("$") and n not in dvars:  # the first occurrence is the design's own list
                dvars[n] = v
        info.designs.append(
            DesignInfo(
                name=name.group(1) if name else f"Design{i + 1}",
                solution=sol.group(1) if sol else "",
                variables=dvars,
                setups=_named_before(block, r"SetupType='HfssDriven"),
                ports=_named_before(block, r"BoundType='(?:Lumped Port|Wave Port)'"),
            )
        )
    return info
