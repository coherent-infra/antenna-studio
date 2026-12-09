"""Pyramidal horn."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.horn.synthesis import synth_horn
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class HornParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gain_db: float = Field(15.0, ge=10.0, le=25.0, description="target gain (dBi)")


class HornAntenna(AntennaDefinition):
    key = "horn"
    label = "Horn"
    family = Family.APERTURE
    substrate_use = SubstrateUse.NONE
    summary = "Optimum-gain pyramidal horn on a standard waveguide; tuned for gain and match."
    Params = HornParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_horn(f0_ghz, params.gain_db)


definition = HornAntenna()
