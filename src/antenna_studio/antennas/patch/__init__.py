"""Inset-fed rectangular microstrip patch."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class PatchAntenna(AntennaDefinition):
    key = "patch"
    label = "Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Inset-fed rectangular patch on a grounded slab; tuned for resonance and match."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return patch_synthesis(f0_ghz * 1e9, sub.er, sub.h_mm, notes=notes)


definition = PatchAntenna()
