"""Rectenna: inset-fed patch whose input impedance is tuned to the conjugate of the rectifier's."""

from __future__ import annotations

import math

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ


def rectifier_impedance(f0_ghz: float, r_ohm: float, cj_pf: float) -> complex:
    """Rectifier input modelled as R ‖ Cj (video resistance and junction capacitance)."""
    y = complex(1.0 / r_ohm, 2 * math.pi * f0_ghz * 1e9 * cj_pf * 1e-12)
    return 1.0 / y


def synth_rectenna(
    f0_ghz: float, er: float, h_mm: float, r_ohm: float, cj_pf: float, notes: list[str] | None = None
) -> dict[str, float]:
    d = dict(patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes))
    zl = rectifier_impedance(f0_ghz, r_ohm, cj_pf)
    lam = C_MM_GHZ / f0_ghz
    d["feed_len_mm"] = max(3.0, 0.04 * lam)  # short stub: the rectifier sits right at the patch
    ratio = min(1.0, max(zl.real, 1.0) / d["R_edge_ohm"])
    d["inset_depth_mm"] = d["patch_L_mm"] / math.pi * math.acos(math.sqrt(ratio))
    d["rectifier_R_ohm"] = zl.real
    d["rectifier_X_ohm"] = zl.imag
    d["target_R_in_ohm"] = zl.real  # antenna must present conj(Z_rectifier)
    d["target_X_in_ohm"] = -zl.imag
    return d
