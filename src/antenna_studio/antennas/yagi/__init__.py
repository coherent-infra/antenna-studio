"""Yagi-Uda array (wire or printed)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.yagi import model as geometry
from antenna_studio.antennas.yagi.synthesis import synth_printed_yagi, synth_yagi
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import ResonanceTuner, StepMatch


class YagiParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n_directors: int = Field(3, ge=1, le=10)


class YagiAntenna(AntennaDefinition):
    key = "yagi"
    label = "Yagi-Uda"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Reflector, driven dipole and 1-10 directors; wire or printed."
    target_s11_db = -12.0
    Params = YagiParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        n = params.n_directors
        return synth_yagi(f0_ghz, n) if sub is None else synth_printed_yagi(f0_ghz, sub.er, sub.h_mm, n)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return geometry.wire_model(req.f0_ghz, synth) if sub is None else geometry.printed_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        lam = 299.792458 / request.f0_ghz
        return ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="drv_L",
            match=StepMatch("sp_r", lo=0.12 * lam, hi=0.40 * lam, step=0.04 * lam),
            target_db=self.target_s11_db,
        )


definition = YagiAntenna()
