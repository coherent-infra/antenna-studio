"""Quarter-wave monopole (wire or printed)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.monopole import model as geometry
from antenna_studio.antennas.monopole.synthesis import synth_monopole, synth_printed_monopole
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import ResonanceTuner, StepMatch


class MonopoleAntenna(AntennaDefinition):
    key = "monopole"
    label = "Monopole"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Quarter-wave monopole: wire over a ground disc, or printed and fed by microstrip."
    target_s11_db = -12.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_monopole(f0_ghz) if sub is None else synth_printed_monopole(f0_ghz, sub.er, sub.h_mm)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return geometry.wire_model(req.f0_ghz, synth) if sub is None else geometry.printed_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        if request.substrate is None:  # wire: ~36 ohm, no matching knob
            return ResonanceTuner(f0_ghz=request.f0_ghz, length_var="mono_L", target_db=self.target_s11_db)
        # Printed: wideband, with several shallow dips that the deepest-dip rule chases back and forth.
        # Judge S11 at f0 and steer by the centre of the -10 dB band instead.
        lam = 299.792458 / request.f0_ghz
        return ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="mono_L",
            match=StepMatch("gnd_gap", lo=0.5, hi=0.15 * lam, step=0.01 * lam),
            target_db=self.target_s11_db,
            goal="band",
        )


definition = MonopoleAntenna()
