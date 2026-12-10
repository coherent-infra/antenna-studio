"""Two-port MIMO patch pair."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.mimo.model import build_model
from antenna_studio.antennas.mimo.synthesis import synth_mimo
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.multi import IsolatedPairTuner
from antenna_studio.tuning.resonance import InsetMatch, ResonanceTuner


class MimoAntenna(AntennaDefinition):
    key = "mimo"
    label = "MIMO"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    ports = 2
    summary = "Two inset-fed patches on one board; tuned for resonance, match and port isolation."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_mimo(f0_ghz, sub.er, sub.h_mm, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> IsolatedPairTuner:
        # the pair is symmetric: port 1 is tuned, then the coupling to port 2 is checked
        inner = ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="patch_L",
            match=InsetMatch(var="inset_y", length_var="patch_L"),
            target_db=self.target_s11_db,
        )
        return IsolatedPairTuner(inner)


definition = MimoAntenna()
