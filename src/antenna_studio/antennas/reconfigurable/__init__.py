"""Frequency-reconfigurable patch."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.reconfigurable.synthesis import synth_reconf
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.models import DesignRequest, SubstrateSpec


class ReconfParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    f_on_ghz: float = Field(gt=0, description="resonance with the switch ON (the lower frequency)")


class ReconfigurableAntenna(AntennaDefinition):
    key = "reconfigurable"
    label = "Reconfigurable"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Patch plus a switched extension: resonates at f0 (switch OFF) or f_on (switch ON)."
    f0_meaning = "resonance with the switch OFF (the higher frequency)"
    Params = ReconfParams

    def validate(self, req: DesignRequest, params: Any) -> None:
        super().validate(req, params)
        ratio = req.f0_ghz / params.f_on_ghz
        if not 1.1 <= ratio <= 2.0:
            raise DesignInputError(
                "Reconfigurable: f0 (switch OFF) must be 1.1 to 2 times f_on (switch ON); "
                f"got {ratio:.3g}. The ON state adds the extension, so it resonates lower."
            )

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_reconf(f0_ghz, params.f_on_ghz, sub.er, sub.h_mm, notes=notes)


definition = ReconfigurableAntenna()
