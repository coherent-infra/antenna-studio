"""Single-feed circularly polarised patch: square patch with two opposite corners truncated.

The two orthogonal modes must split by Δf/f0 = 1/Q; for truncated corners that takes a removed
area ΔS/S = 1/(2Q) (Garg et al., *Microstrip Antenna Design Handbook*, ch. 8). Two corners of
leg c remove c², so c/L = sqrt(1/(2Q)).
"""

from __future__ import annotations

import math

from antenna_studio.antennas.patch.synthesis import inset_depth
from antenna_studio.constants import C0_M_S, C_MM_GHZ, Z0_OHM
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm

CUT_RANGE = (0.04, 0.32)  # corner-cut leg as a fraction of the patch side
LEAD_MM = 3.0  # 50 ohm lead between the port and the matching transformer
XFMR_POS_MM = 2.0  # 50 ohm line from the patch edge to the transformer


def patch_q_estimate(f0_ghz: float, er: float, h_mm: float, tand: float, w_over_l: float = 1.0) -> tuple[float, float]:
    """(total Q, radiation Q). Radiation Q from the Jackson–Alexopoulos bandwidth
    (BW_VSWR<2 = 1/(Q√2)), combined with dielectric loss: 1/Q = 1/Q_rad + tan δ."""
    lam = C_MM_GHZ / f0_ghz
    bw = 3.77 * (er - 1) / er**2 * w_over_l * (h_mm / lam)
    q_rad = 1.0 / (math.sqrt(2) * max(bw, 1e-4))
    return 1.0 / (1.0 / q_rad + max(tand, 0.0)), q_rad


def synth_cp_patch(
    f0_ghz: float, er: float, h_mm: float, z0: float = Z0_OHM, tand: float = 0.02, notes: list[str] | None = None
) -> dict[str, float]:
    c = C0_M_S
    f0 = f0_ghz * 1e9
    h = h_mm * 1e-3
    L = c / (2 * f0 * math.sqrt((er + 1) / 2))
    for _ in range(30):  # square patch: W = L, solve L self-consistently
        ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 12 * h / L) ** -0.5
        dL = 0.412 * h * ((ee + 0.3) * (L / h + 0.264)) / ((ee - 0.258) * (L / h + 0.8))
        L = c / (2 * f0 * math.sqrt(ee)) - 2 * dL
    R_edge = 90 * er**2 / (er - 1)  # L/W = 1
    y0 = inset_depth(L, R_edge, z0, notes)
    Wf = microstrip_width_mm(er, h_mm, z0) * 1e-3
    mm = 1e3
    q, _q_rad = patch_q_estimate(f0_ghz, er, h_mm, tand)
    fw_mm = Wf * mm
    t_len = C_MM_GHZ / f0_ghz / math.sqrt(eps_eff_ms(fw_mm / h_mm, er)) / 4
    cut_ratio = min(max(math.sqrt(1.0 / (2.0 * q)), CUT_RANGE[0]), CUT_RANGE[1])
    return {
        "patch_L_mm": L * mm,
        "Q_estimate": q,
        "eps_eff": ee,
        "R_edge_ohm": R_edge,
        "inset_depth_mm": y0 * mm,
        "feed_width_mm": fw_mm,
        "feed_len_mm": XFMR_POS_MM + t_len + LEAD_MM,
        "xfmr_Z_ohm": z0,  # matching transformer: plain 50 ohm line until the CP is right
        "xfmr_width_mm": fw_mm,
        "xfmr_len_mm": t_len,
        "xfmr_pos_mm": XFMR_POS_MM,
        "lead_mm": LEAD_MM,
        "cut_ratio": cut_ratio,
        "cut_mm": cut_ratio * L * mm,
        "sub_W_mm": (L + 6 * h) * mm,
    }
