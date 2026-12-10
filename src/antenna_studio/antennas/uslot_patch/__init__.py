"""Wideband U-slot patch: probe-fed, on a thick low-permittivity board."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from antenna_studio.antennas.uslot_patch.model import build_model
from antenna_studio.antennas.uslot_patch.synthesis import synth_uslot_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.dual import DualResonanceTuner
from antenna_studio.tuning.project import TunedVar


class USlotParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bw_pct: float = Field(default=15.0, ge=4, le=40, description="band to match, % of f0 (centred on f0)")


class USlotPatchAntenna(AntennaDefinition):
    key = "uslot_patch"
    label = "U-slot Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Probe-fed patch with a U-shaped slot on a thick, low-er board; tuned to match a band around f0."
    f0_meaning = "centre of the band"
    Params = USlotParams
    target_s11_db = -10.0

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_uslot_patch(f0_ghz, sub.er, sub.h_mm, bw_pct=params.bw_pct, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> DualResonanceTuner:
        v = {x.name: x.value for x in model.variables}
        t, yb, length = v["slot_t"], v["slot_yb"], v["patch_L"]
        l_lo = 0.8 * length
        # the probe strip (4 probe_r wide) must clear the arms even at the widest slot (2 t)
        ws_min = max(0.25 * v["patch_W"], 2 * (2 * t) + 5 * v["probe_r"])
        params: Any = self.parse_params(request)
        bw = params.bw_pct
        f0 = request.f0_ghz
        return DualResonanceTuner(
            f0_ghz=f0,
            variables=(
                TunedVar("slot_ls", 0.45 * v["slot_ls"], 0.92 * l_lo - yb, frequency=True),
                TunedVar("slot_ws", ws_min, 0.85 * v["patch_W"], frequency=True),
                TunedVar("patch_L", l_lo, 1.3 * length, frequency=True),
                TunedVar("feed_f", 0.1, 0.85),
                TunedVar("slot_t", 0.5 * t, 2 * t),
            ),
            band=(f0 * (1 - bw / 200), f0 * (1 + bw / 200)),
            target_db=self.target_s11_db,
            coverage_pct=90.0,
            max_iter=24,
            # starting d ln f / d ln x, measured in HFSS (AEDT 2025 R2) on the 5.8 GHz design on
            # 3.175 mm RT/duroid 5880; refined by Broyden updates during each tune
            jacobian=((-0.24, -0.28, -0.37), (-0.12, 0.0, -0.48)),
        )


definition = USlotPatchAntenna()
