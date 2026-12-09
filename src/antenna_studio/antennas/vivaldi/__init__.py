"""Antipodal Vivaldi."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.vivaldi.synthesis import synth_vivaldi
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class VivaldiAntenna(AntennaDefinition):
    key = "vivaldi"
    label = "Vivaldi"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.REQUIRED
    summary = "Antipodal exponential taper; tuned for the lower cutoff and coverage of f0 to 3 f0."
    f0_meaning = "lower edge of the band (band = f0 to 3 f0)"

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_vivaldi(f0_ghz, sub.er, sub.h_mm)


definition = VivaldiAntenna()
