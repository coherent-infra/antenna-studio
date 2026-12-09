"""Band-notched UWB antenna (BSFA)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.bsfa.synthesis import synth_bsfa
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.models import DesignRequest, SubstrateSpec


class BsfaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    f_start_ghz: float = Field(gt=0, description="lower edge of the UWB band (GHz)")


class BsfaAntenna(AntennaDefinition):
    key = "bsfa"
    label = "BSFA"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.REQUIRED
    summary = "Half-disc UWB monopole with two stubs that cut a notch at f0; tuned for the notch centre."
    f0_meaning = "centre of the band-stop notch"
    Params = BsfaParams

    def validate(self, req: DesignRequest, params: Any) -> None:
        super().validate(req, params)
        if not params.f_start_ghz < req.f0_ghz / 1.2:
            raise DesignInputError("BSFA: the band start f_start must be at least 20 % below the notch f0.")

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_bsfa(f0_ghz, params.f_start_ghz, sub.er, sub.h_mm)


definition = BsfaAntenna()
