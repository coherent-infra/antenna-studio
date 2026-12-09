"""Rectenna: patch conjugate-matched to a rectifier."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.rectenna.synthesis import synth_rectenna
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class RectennaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    r_ohm: float = Field(150.0, gt=0, description="rectifier video resistance (ohm)")
    cj_pf: float = Field(0.18, ge=0, description="diode junction capacitance (pF)")


class RectennaAntenna(AntennaDefinition):
    key = "rectenna"
    label = "Rectenna"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Patch whose input impedance is tuned to the conjugate of the rectifier (R || Cj)."
    Params = RectennaParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_rectenna(f0_ghz, sub.er, sub.h_mm, params.r_ohm, params.cj_pf, notes=notes)


definition = RectennaAntenna()
