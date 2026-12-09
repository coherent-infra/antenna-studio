"""Two-port MIMO patch pair."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.mimo.synthesis import synth_mimo
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class MimoAntenna(AntennaDefinition):
    key = "mimo"
    label = "MIMO"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    ports = 2
    summary = "Two inset-fed patches on one board; tuned for resonance, match and port isolation."

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_mimo(f0_ghz, sub.er, sub.h_mm, notes=notes)


definition = MimoAntenna()
