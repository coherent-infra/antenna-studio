"""Patch framed by an EBG / metasurface."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.ebg_patch.model import build_model
from antenna_studio.antennas.ebg_patch.synthesis import GAP_RANGE, synth_ebg_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import InsetMatch, Refine, ResonanceTuner


class EbgPatchAntenna(AntennaDefinition):
    key = "ebg_patch"
    label = "EBG Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Inset-fed patch framed by periodic square cells; tuned for resonance, match and gain."
    target_s11_db = -15.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_ebg_patch(f0_ghz, sub.er, sub.h_mm, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        # resonance and match first, then the cell gap for the highest peak gain
        g0 = model.variable("ebg_g").value
        return ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="patch_L",
            match=InsetMatch(var="inset_y", length_var="patch_L"),
            target_db=self.target_s11_db,
            max_iter=14,
            refine=Refine(
                "ebg_g",
                GAP_RANGE[0] * g0,
                GAP_RANGE[1] * g0,
                step=0.4,
                min_step=0.08,
                metric="gain",
                relative=True,
                eps=0.05,
            ),
        )


definition = EbgPatchAntenna()
