"""Half-wave dipole (wire or printed)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.dipole.synthesis import synth_dipole, synth_printed_dipole
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class DipoleAntenna(AntennaDefinition):
    key = "dipole"
    label = "Dipole"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Centre-fed half-wave dipole: wire in free space or printed strip on a substrate."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_dipole(f0_ghz) if sub is None else synth_printed_dipole(f0_ghz, sub.er, sub.h_mm)


definition = DipoleAntenna()
