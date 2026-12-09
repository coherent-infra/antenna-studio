"""Wideband U-slot patch."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.uslot_patch.synthesis import synth_uslot_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class USlotPatchAntenna(AntennaDefinition):
    key = "uslot_patch"
    label = "U-slot Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Inset-fed patch with a U-shaped slot; tuned for centre frequency, match and bandwidth."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_uslot_patch(f0_ghz, sub.er, sub.h_mm, notes=notes)


definition = USlotPatchAntenna()
