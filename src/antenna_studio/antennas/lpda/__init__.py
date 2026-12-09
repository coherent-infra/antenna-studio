"""Log-periodic dipole array."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.lpda.synthesis import synth_lpda
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class LpdaAntenna(AntennaDefinition):
    key = "lpda"
    label = "LPDA"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.NONE
    summary = "Carrel log-periodic dipole array with a transposed boom feed; covers f0 to 2 f0."
    f0_meaning = "lower edge of the band (band = f0 to 2 f0)"

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        return synth_lpda(f0_ghz)


definition = LpdaAntenna()
