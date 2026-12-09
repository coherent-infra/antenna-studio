"""Microstrip-fed slot antenna."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.slot.synthesis import synth_slot
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class SlotAntenna(AntennaDefinition):
    key = "slot"
    label = "Slot"
    family = Family.APERTURE
    substrate_use = SubstrateUse.REQUIRED
    summary = "Half-wave slot in the ground plane fed by an offset open-ended microstrip line."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_slot(f0_ghz, sub.er, sub.h_mm)


definition = SlotAntenna()
