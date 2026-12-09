"""Inset-fed rectangular microstrip patch."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.patch.model import build_model
from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import InsetMatch, ResonanceTuner


class PatchAntenna(AntennaDefinition):
    key = "patch"
    label = "Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Inset-fed rectangular patch on a grounded slab; tuned for resonance and match."
    target_s11_db = -15.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return patch_synthesis(f0_ghz * 1e9, sub.er, sub.h_mm, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        return ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="patch_L",
            match=InsetMatch(var="inset_y", length_var="patch_L"),
            target_db=self.target_s11_db,
        )


definition = PatchAntenna()
