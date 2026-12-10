"""Frequency-reconfigurable patch."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.reconfigurable.model import R_OFF_OHM, R_ON_OHM, build_model
from antenna_studio.antennas.reconfigurable.synthesis import synth_reconf
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.multi import SwitchedTuner
from antenna_studio.tuning.resonance import InsetMatch, ResonanceTuner


class ReconfParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    f_on_ghz: float | None = Field(
        default=None, gt=0, description="resonance with the switch ON (the lower frequency); default 0.8 f0"
    )


ON_RATIO = 0.8  # default f_on / f0


def f_on(f0_ghz: float, params: Any) -> float:
    return params.f_on_ghz if params.f_on_ghz is not None else ON_RATIO * f0_ghz


class ReconfigurableAntenna(AntennaDefinition):
    key = "reconfigurable"
    label = "Reconfigurable"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Patch plus a switched extension: resonates at f0 (switch OFF) or f_on (switch ON)."
    f0_meaning = "resonance with the switch OFF (the higher frequency)"
    Params = ReconfParams
    target_s11_db = -10.0

    def validate(self, req: DesignRequest, params: Any) -> None:
        super().validate(req, params)
        ratio = req.f0_ghz / f_on(req.f0_ghz, params)
        if not 1.1 <= ratio <= 2.0:
            raise DesignInputError(
                "Reconfigurable: f0 (switch OFF) must be 1.1 to 2 times f_on (switch ON); "
                f"got {ratio:.3g}. The ON state adds the extension, so it resonates lower."
            )

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_reconf(f0_ghz, f_on(f0_ghz, params), sub.er, sub.h_mm, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, f_on(req.f0_ghz, params), sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> SwitchedTuner:
        off = ResonanceTuner(
            f0_ghz=request.f0_ghz,
            length_var="patch_L1",
            match=InsetMatch(var="inset_y", length_var="patch_L1"),
            target_db=self.target_s11_db,
            freq_tol=0.01,
            max_iter=8,
        )
        return SwitchedTuner(
            off,
            f_on_ghz=f_on(request.f0_ghz, self.parse_params(request)),
            r_off=R_OFF_OHM,
            r_on=R_ON_OHM,
            target_db=self.target_s11_db,
            ext_range=(model.variable("ext_L").value * 0.2, model.variable("ext_max").value),
        )


definition = ReconfigurableAntenna()
