"""1x2 or 1x4 patch array with a corporate feed."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from antenna_studio.antennas.patch_array.model import build_model
from antenna_studio.antennas.patch_array.synthesis import synth_patch_array
from antenna_studio.constants import Z0_OHM
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.resonance import InsetMatch, ResonanceTuner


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
    target_s11_db = -12.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_patch_array(f0_ghz, sub.er, sub.h_mm, params.n_elements, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def variants(self) -> tuple[str, ...]:
        return ("patch_array-1x2", "patch_array-1x4")

    def variant(self, request: DesignRequest) -> str:
        return f"patch_array-1x{self.parse_params(request).n_elements}"  # type: ignore[attr-defined]

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        # Every element shares patch_L and inset_y. The half-wave branches and quarter-wave
        # transformers map the input to the element impedance in closed form (see synthesis):
        # 1x2: R_in = 2500 / R_el; 1x4: R_in = R_el.
        n = sum(1 for s in model.shapes if s.name.startswith("Elem"))
        match = (
            InsetMatch("inset_y", "patch_L", scale=Z0_OHM**2, invert=True)
            if n == 2
            else InsetMatch("inset_y", "patch_L")
        )
        return ResonanceTuner(f0_ghz=request.f0_ghz, length_var="patch_L", match=match, target_db=self.target_s11_db)


definition = PatchArrayAntenna()
