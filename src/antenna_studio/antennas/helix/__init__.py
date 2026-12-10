"""Axial-mode helix."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.helix.model import build_model
from antenna_studio.antennas.helix.synthesis import synth_helix
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.aperture import HelixTuner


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

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return build_model(req.f0_ghz, synth, params.n_turns)

    def tuner(self, request: DesignRequest, model: Model) -> HelixTuner:
        wr = model.variable("hx_wr").value
        pitch = synth_helix(request.f0_ghz, self.parse_params(request).n_turns)["pitch_mm"]  # type: ignore[attr-defined]
        return HelixTuner(f0_ghz=request.f0_ghz, gap_range=(2.5 * wr, 0.35 * pitch), target_db=self.target_s11_db)


definition = HelixAntenna()
