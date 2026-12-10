"""Log-periodic dipole array."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.lpda.model import build_model
from antenna_studio.antennas.lpda.synthesis import BAND_FACTOR, synth_lpda
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.wideband import ShapeTuner


class LpdaAntenna(AntennaDefinition):
    key = "lpda"
    label = "LPDA"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.NONE
    summary = "Carrel log-periodic dipole array with a transposed boom feed; covers f0 to 2 f0."
    f0_meaning = "lower edge of the band (band = f0 to 2 f0)"

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_lpda(f0_ghz)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return build_model(req.f0_ghz, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ShapeTuner:
        # the size scale puts the lower -10 dB edge on f0; the boom gap is not tuned (it moves the port)
        return ShapeTuner(
            f0_ghz=request.f0_ghz,
            scale_var="lp_s",
            scale_range=(0.7, 1.4),
            shape=(),
            band_factor=BAND_FACTOR,
            freq_tol=0.05,
            coverage_pct=85.0,
            worst_db=-6.0,
            max_iter=8,
            target_db=self.target_s11_db,
        )


definition = LpdaAntenna()
