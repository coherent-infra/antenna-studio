"""What a tuner needs from an EM solver. Backends (HFSS, later openEMS) implement this."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, runtime_checkable

from antenna_studio.core.results import PortResponse


@runtime_checkable
class Solver(Protocol):
    """A model that is already drawn in the solver and can be re-solved after changing variables."""

    def set_variables(self, values: Mapping[str, float]) -> None:
        """Change design variables (model units) before the next solve."""

    def solve(self) -> PortResponse:
        """Solve and return the response at the first port."""
