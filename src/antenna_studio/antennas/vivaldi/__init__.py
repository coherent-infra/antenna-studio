"""Antipodal Vivaldi."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.vivaldi.model import BAND_FACTOR, build_model
from antenna_studio.antennas.vivaldi.synthesis import synth_vivaldi
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.wideband import ShapeTuner, ShapeVar


class VivaldiAntenna(AntennaDefinition):
    key = "vivaldi"
    label = "Vivaldi"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.REQUIRED
    summary = "Antipodal exponential taper; tuned for the lower cutoff and coverage of f0 to 3 f0."
    f0_meaning = "lower edge of the band (band = f0 to 3 f0)"
    target_s11_db = -10.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_vivaldi(f0_ghz, sub.er, sub.h_mm)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ShapeTuner:
        # size for the lower edge, then the flare shape for the match across f0 .. 3 f0. The
        # synthesized size puts the edge near f0 on FR4 (HFSS); much larger boards exceed the mesh
        # limit of the Ansys Student licence, so the size stays within 0.8 to 1.15 of it.
        return ShapeTuner(
            f0_ghz=request.f0_ghz,
            scale_var="viv_s",
            scale_range=(0.8, 1.15),
            max_iter=20,
            shape=(
                ShapeVar("rn", 1.5, 9.0, 0.25),
                ShapeVar("vk", 0.6, 1.7, 0.15),
                ShapeVar("rin", 0.55, 0.92, 0.06),
            ),
            band_factor=BAND_FACTOR,
            target_db=self.target_s11_db,
        )


definition = VivaldiAntenna()
