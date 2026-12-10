"""Microstrip-fed slot antenna."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.slot.model import build_model
from antenna_studio.antennas.slot.synthesis import OFFSET_MAX, ZT_RANGE, synth_slot
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.slot import SlotTuner


class SlotAntenna(AntennaDefinition):
    key = "slot"
    label = "Slot"
    family = Family.APERTURE
    substrate_use = SubstrateUse.REQUIRED
    summary = "Half-wave slot in the ground plane fed by an offset open-ended microstrip line."
    target_s11_db = -15.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_slot(f0_ghz, sub.er, sub.h_mm)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> SlotTuner:
        # slot length from its resonance, feed offset (then a transformer) from the resistance,
        # stub from the reactance
        sub = request.substrate
        assert sub is not None
        return SlotTuner(
            f0_ghz=request.f0_ghz,
            er=sub.er,
            h_mm=sub.h_mm,
            feed_len_mm=model.variable("feed_len").value,
            target_db=self.target_s11_db,
            offset_max=OFFSET_MAX,
            zt_range=ZT_RANGE,
        )


definition = SlotAntenna()
