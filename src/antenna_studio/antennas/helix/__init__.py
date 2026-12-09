"""Axial-mode helix."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.helix.synthesis import synth_helix
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class HelixParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n_turns: int = Field(6, ge=3, le=12)


class HelixAntenna(AntennaDefinition):
    key = "helix"
    label = "Helix"
    family = Family.TRAVELLING_WAVE
    substrate_use = SubstrateUse.NONE
    summary = "Axial-mode helix over a ground plane; tuned for centre frequency, match and axial ratio."
    Params = HelixParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_helix(f0_ghz, params.n_turns)


definition = HelixAntenna()
