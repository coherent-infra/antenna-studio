"""1x2 or 1x4 patch array with a corporate feed."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from antenna_studio.antennas.patch_array.synthesis import synth_patch_array
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.models import SubstrateSpec


class PatchArrayParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n_elements: Literal[2, 4] = 4


class PatchArrayAntenna(AntennaDefinition):
    key = "patch_array"
    label = "Patch Array"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "1x2 or 1x4 inset-fed patches with a binary corporate microstrip feed."
    Params = PatchArrayParams

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_patch_array(f0_ghz, sub.er, sub.h_mm, params.n_elements, notes=notes)


definition = PatchArrayAntenna()
