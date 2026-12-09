"""Patch framed by an EBG / metasurface."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.ebg_patch.synthesis import synth_ebg_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class EbgPatchAntenna(AntennaDefinition):
    key = "ebg_patch"
    label = "EBG Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Inset-fed patch framed by periodic square cells; tuned for resonance, match and gain."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_ebg_patch(f0_ghz, sub.er, sub.h_mm, notes=notes)


definition = EbgPatchAntenna()
