"""Axial-mode helix over a circular ground plane (Kraus).

Circumference C = λ, pitch angle 13°. Gain and beamwidth estimates are Kraus's empirical
formulas, valid for 3/4 < C/λ < 4/3, 12° < α < 14° and more than 3 turns.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ

PITCH_ANGLE_DEG = 13.0
TURNS_RANGE = (3, 12)


def synth_helix(f0_ghz: float, nt: int) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    C = 1.0 * lam  # circumference = 1 wavelength
    alpha = math.radians(PITCH_ANGLE_DEG)
    S = C * math.tan(alpha)
    wr = max(0.4, 0.008 * lam)
    g = max(3.0 * wr, 0.12 * S)  # height of the first turn above the ground plane
    cl, sl = C / lam, S / lam
    return {
        "wavelength_mm": lam,
        "circumference_mm": C,
        "radius_mm": C / (2 * math.pi),
        "pitch_mm": S,
        "pitch_angle_deg": math.degrees(alpha),
        "turns": float(nt),
        "wire_radius_mm": wr,
        "start_gap_mm": g,
        "ground_radius_mm": 0.45 * lam,
        "total_height_mm": g + nt * S,
        "est_gain_dBi": 10 * math.log10(15 * cl**2 * nt * sl),
        "est_HPBW_deg": 52.0 / (cl * math.sqrt(nt * sl)),
    }
