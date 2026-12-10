"""Circularly polarised patch (truncated corners)."""

from __future__ import annotations

from typing import Any

from antenna_studio.antennas.cp_patch.model import ZT_RANGE, build_model
from antenna_studio.antennas.cp_patch.synthesis import CUT_RANGE, synth_cp_patch
from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse
from antenna_studio.core.geometry import Model
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult
from antenna_studio.tuning.polarisation import CpTuner, QuarterWaveFeed


class CPPatchAntenna(AntennaDefinition):
    key = "cp_patch"
    label = "CP Patch"
    family = Family.MICROSTRIP
    substrate_use = SubstrateUse.REQUIRED
    summary = "Square patch with two truncated corners and a quarter-wave feed; tuned for axial ratio and match."
    target_s11_db = -10.0  # with axial ratio <= 3 dB: the usual CP specification

    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        assert sub is not None
        return synth_cp_patch(f0_ghz, sub.er, sub.h_mm, tand=sub.tand, notes=notes)

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        assert sub is not None
        return build_model(req.f0_ghz, sub, synth)

    def tuner(self, request: DesignRequest, model: Model) -> CpTuner:
        # axial-ratio minimum onto f0 (patch side), its depth (corner cut), and the match
        # (quarter-wave transformer)
        sub = request.substrate
        assert sub is not None
        return CpTuner(
            f0_ghz=request.f0_ghz,
            feed=QuarterWaveFeed(
                er=sub.er,
                h_mm=sub.h_mm,
                feed_len_mm=model.variable("feed_len").value,
                feed_w_mm=model.variable("feed_w").value,
                zt_range=ZT_RANGE,
            ),
            cut_range=CUT_RANGE,
            target_db=self.target_s11_db,
        )


definition = CPPatchAntenna()
