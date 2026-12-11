"""The range each tuned variable may move in, in the variable's own unit, for results and reports.

Only ranges that map exactly onto a model variable are given. A knob set through another quantity
(an inset depth from the input resistance, a transformer from its impedance, a stub from a
fraction of a wavelength) has no fixed range here and is left out.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def _scaled(
    var: str | None, ratio: tuple[float, float] | None, start: Mapping[str, float]
) -> dict[str, tuple[float, float]]:
    if not var or ratio is None or var not in start:
        return {}
    return {var: (ratio[0] * start[var], ratio[1] * start[var])}


def knob_ranges(tuner: Any, start: Mapping[str, float]) -> dict[str, tuple[float, float]]:
    """``{variable: (lo, hi)}`` for the knobs of ``tuner`` whose range is fixed in model units."""
    out: dict[str, tuple[float, float]] = {}
    name = type(tuner).__name__
    if name == "IsolatedPairTuner":
        return knob_ranges(tuner.inner, start)
    if name == "SwitchedTuner":
        out.update(knob_ranges(tuner.off, start))
        out[tuner.ext_var] = (tuner.ext_range[0], tuner.ext_range[1])
        return out
    for v in getattr(tuner, "variables", ()) or ():  # ProjectTuner, DualResonanceTuner
        out[v.name] = (v.lo, v.hi)
    if name == "ShapeTuner":
        out[tuner.scale_var] = (tuner.scale_range[0], tuner.scale_range[1])
        for v in tuner.shape:
            out[v.name] = (v.lo, v.hi)
    if name in ("ResonanceTuner", "SlotTuner", "CpTuner"):
        out.update(_scaled(tuner.length_var, tuner.length_range, start))
    if name == "ResonanceTuner":
        m = tuner.match
        if m is not None and hasattr(m, "lo") and hasattr(m, "hi"):  # a stepped match (InsetMatch has none)
            out[m.var] = (m.lo, m.hi)
        ref = tuner.refine
        if ref is not None and not ref.relative:
            out[ref.var] = (ref.lo, ref.hi)
    if name == "CpTuner":
        out[tuner.cut_var] = (tuner.cut_range[0], tuner.cut_range[1])  # cut_r is that same fraction
    if name == "NotchTuner":
        out[tuner.length_var] = (tuner.length_range[0], tuner.length_range[1])
    if name == "HelixTuner":
        out[tuner.scale_var] = (tuner.scale_range[0], tuner.scale_range[1])  # hx_s starts at 1
        out[tuner.match_var] = (tuner.match_range[0], tuner.match_range[1])
        out[tuner.pitch_var] = (tuner.pitch_range[0], tuner.pitch_range[1])
    return {k: (float(lo), float(hi)) for k, (lo, hi) in out.items()}
