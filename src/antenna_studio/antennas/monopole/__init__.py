"""Quarter-wave monopole (wire or printed)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.monopole.synthesis import synth_monopole, synth_printed_monopole
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class MonopoleAntenna(AntennaDefinition):
    key = "monopole"
    label = "Monopole"
    family = Family.WIRE
    substrate_use = SubstrateUse.OPTIONAL
    summary = "Quarter-wave monopole: wire over a ground disc, or printed and fed by microstrip."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_monopole(f0_ghz) if sub is None else synth_printed_monopole(f0_ghz, sub.er, sub.h_mm)


definition = MonopoleAntenna()
