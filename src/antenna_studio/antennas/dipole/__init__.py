"""Half-wave dipole (wire or printed)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.dipole import model as geometry
from antenna_studio.antennas.dipole.synthesis import synth_dipole, synth_printed_dipole
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import ResonanceTuner


class DipoleAntenna(AntennaDefinition):
    key = "dipole"
    label = "Dipole"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Centre-fed half-wave dipole: wire in free space or printed strip on a substrate."
    target_s11_db = -12.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_dipole(f0_ghz) if sub is None else synth_printed_dipole(f0_ghz, sub.er, sub.h_mm)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        return geometry.wire_model(req.f0_ghz, synth) if sub is None else geometry.printed_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        # no matching knob: a dipole's ~73 ohm input resistance is set by physics
        return ResonanceTuner(f0_ghz=request.f0_ghz, length_var="dip_L", target_db=self.target_s11_db)


definition = DipoleAntenna()
