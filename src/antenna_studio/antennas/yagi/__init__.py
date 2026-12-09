"""Yagi-Uda array (wire or printed)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.yagi.synthesis import synth_printed_yagi, synth_yagi
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class YagiParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n_directors: int = Field(3, ge=1, le=10)


class YagiAntenna(AntennaDefinition):
    key = "yagi"
    label = "Yagi-Uda"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Reflector, driven dipole and 1-10 directors; wire or printed."
    Params = YagiParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        n = params.n_directors
        return synth_yagi(f0_ghz, n) if sub is None else synth_printed_yagi(f0_ghz, sub.er, sub.h_mm, n)


definition = YagiAntenna()
