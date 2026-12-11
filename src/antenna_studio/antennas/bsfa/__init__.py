"""Band-notched UWB antenna (BSFA)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.bsfa.model import build_model
from antenna_studio.antennas.bsfa.synthesis import synth_bsfa
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.notch import NotchTuner


class BsfaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    f_start_ghz: float | None = Field(
        default=None,
        gt=0,
        description="lower edge of the UWB band (GHz); default f0 / 1.77 (3.1 GHz for a 5.5 GHz notch)",
    )


START_RATIO = 3.1 / 5.5  # UWB band start over the usual WLAN notch


def f_start(f0_ghz: float, params: Any) -> float:
    return params.f_start_ghz if params.f_start_ghz is not None else START_RATIO * f0_ghz


class BsfaAntenna(AntennaDefinition):
    key = "bsfa"
    label = "BSFA"
    family = Family.WIDEBAND
    substrate_use = SubstrateUse.REQUIRED
    summary = "Half-disc UWB monopole with two coupled strips that cut a notch at f0; tuned for the notch centre."
    f0_meaning = "centre of the band-stop notch"
    Params = BsfaParams
    target_s11_db = -10.0

    def validate(self, req: DesignRequest, params: Any) -> None:
        super().validate(req, params)
        if not f_start(req.f0_ghz, params) < req.f0_ghz / 1.2:
            raise DesignInputError("BSFA: the band start f_start must be at least 20 % below the notch f0.")

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_bsfa(f0_ghz, f_start(f0_ghz, params), sub.er, sub.h_mm)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, f_start(req.f0_ghz, params), sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> NotchTuner:
        # the strip length sets the notch: (Ls + c0) scales with 1 / f_notch
        lam = model.variable("Ls").value
        return NotchTuner(f0_ghz=request.f0_ghz, length_range=(1.0, max(4 * lam, 20.0)), target_db=self.target_s11_db)


definition = BsfaAntenna()
