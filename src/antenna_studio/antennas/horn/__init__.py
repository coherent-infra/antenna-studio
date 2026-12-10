"""Pyramidal horn."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.horn.model import build_model
from antenna_studio.antennas.horn.synthesis import synth_horn
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.aperture import HornTuner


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
    target_s11_db = -15.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_horn(f0_ghz, params.gain_db)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return build_model(req.f0_ghz, synth)

    def tuner(self, request: DesignRequest, model: Model) -> HornTuner:
        f0 = request.f0_ghz
        gain: float = self.parse_params(request).gain_db  # type: ignore[attr-defined]

        def flare(design_gain: float) -> tuple[float, float, float]:
            d = synth_horn(f0, design_gain)
            return d["horn_a1_mm"], d["horn_b1_mm"], d["horn_len_mm"]

        return HornTuner(f0_ghz=f0, gain_db=gain, flare=flare, target_db=self.target_s11_db)


definition = HornAntenna()
