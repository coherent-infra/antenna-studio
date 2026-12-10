"""Rectenna: patch conjugate-matched to a rectifier."""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.patch.model import build_model
from antenna_studio.antennas.rectenna.synthesis import synth_rectenna
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.multi import ConjugateTuner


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

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        # the patch, with its port standing in for the rectifier
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth, name="rectenna")

    def tuner(self, request: DesignRequest, model: Model) -> ConjugateTuner:
        p: Any = self.parse_params(request)
        load = 1 / complex(1 / p.r_ohm, 2 * math.pi * request.f0_ghz * 1e9 * p.cj_pf * 1e-12)  # R || Cj
        return ConjugateTuner(f0_ghz=request.f0_ghz, load_ohm=load)


definition = RectennaAntenna()
