"""What every tuner offers the workflow."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Protocol

from antenna_studio.solver.base import Solver

if TYPE_CHECKING:
    from antenna_studio.tuning.resonance import TuneResult


class Tuner(Protocol):
    @property
    def knobs(self) -> list[str]:
        """Every variable the tuner may change."""

    def run(self, solver: Solver, start: Mapping[str, float]) -> TuneResult:
        """Solve and adjust ``start`` until the targets are met or the solves run out."""
