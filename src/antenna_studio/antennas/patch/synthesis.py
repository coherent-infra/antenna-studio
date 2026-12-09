"""Inset-fed rectangular microstrip patch: transmission-line (cavity) model.

References: C. A. Balanis, *Antenna Theory*, 4th ed., §14.2 (W, εeff, ΔL, L, edge resistance);
inset depth from Z_in(y0) = R_edge · cos²(π y0 / L).
"""

from __future__ import annotations

import math

from antenna_studio.constants import C0_M_S, Z0_OHM
from antenna_studio.core.transmission_lines import microstrip_width_mm


def inset_depth(L: float, r_edge: float, z_target: float, notes: list[str] | None = None) -> float:
    """Inset depth (same unit as L) that brings the edge resistance down to ``z_target``.

    If the edge resistance is already below the target, no inset can match it (the closed form
    would take acos of a number > 1). The feed is put at the edge and a note explains why.
    """
    if r_edge <= z_target:
        if notes is not None:
            notes.append(
                f"Edge resistance {r_edge:.1f} ohm is below {z_target:g} ohm, so an inset cannot match it: "
                "the feed starts at the patch edge. Use a quarter-wave transformer or a thinner/higher-er board."
            )
        return 0.0
    return (L / math.pi) * math.acos(math.sqrt(z_target / r_edge))


def patch_synthesis(
    f0_hz: float, er: float, h_mm: float, z0: float = Z0_OHM, notes: list[str] | None = None
) -> dict[str, float]:
    c = C0_M_S
    h = h_mm * 1e-3

    W = c / (2 * f0_hz) * math.sqrt(2 / (er + 1))
    eps_eff = (er + 1) / 2 + (er - 1) / 2 * (1 + 12 * h / W) ** -0.5
    dL = 0.412 * h * ((eps_eff + 0.3) * (W / h + 0.264)) / ((eps_eff - 0.258) * (W / h + 0.8))
    L = c / (2 * f0_hz * math.sqrt(eps_eff)) - 2 * dL

    R_edge = 90 * er**2 / (er - 1) * (L / W) ** 2
    y0 = inset_depth(L, R_edge, z0, notes)

    Wf = microstrip_width_mm(er, h_mm, z0) * 1e-3

    lam_g = c / (f0_hz * math.sqrt(eps_eff))
    feed_len = max(8e-3, 0.25 * lam_g)

    mm = 1e3
    return {
        "patch_W_mm": W * mm,
        "patch_L_mm": L * mm,
        "eps_eff": eps_eff,
        "R_edge_ohm": R_edge,
        "inset_depth_mm": y0 * mm,
        "feed_width_mm": Wf * mm,
        "feed_len_mm": feed_len * mm,
        "sub_W_mm": (W + 6 * h) * mm,
    }
