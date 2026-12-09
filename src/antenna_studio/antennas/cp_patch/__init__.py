"""Circularly polarised patch (truncated corners)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.cp_patch.synthesis import synth_cp_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class CPPatchAntenna(AntennaDefinition):
    key = "cp_patch"
    label = "CP Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Square patch with two truncated corners; tuned for resonance, match and axial ratio."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_cp_patch(f0_ghz, sub.er, sub.h_mm, tand=sub.tand, notes=notes)


definition = CPPatchAntenna()
