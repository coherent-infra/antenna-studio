"""Axial-mode helix over a circular ground plane (Kraus).

Circumference C = λ, pitch angle 13°. Gain and beamwidth estimates are Kraus's empirical
formulas, valid for 3/4 < C/λ < 4/3, 12° < α < 14° and more than 3 turns.

An axial-mode helix has a terminal resistance of about 140 ohm (Kraus: R ≈ 140 C/λ). To match
50 ohm, its first quarter turn is a flat strip just above the ground plane (Kraus's practical
feed): a quarter turn is λ/4 long, so the strip is a quarter-wave transformer of impedance
sqrt(50 · 140) ≈ 84 ohm, an air microstrip of width w over height h.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ

PITCH_ANGLE_DEG = 13.0
TURNS_RANGE = (3, 12)
HELIX_OHM = 140.0  # terminal resistance of an axial-mode helix with C = λ (Kraus)
PORT_OHM = 50.0


def air_microstrip_ohm(w_over_h: float) -> float:
    """Characteristic impedance of a strip of width w at height h over a ground plane, in air
    (Hammerstad; within about 1 % for 0.1 < w/h < 10)."""
    u = w_over_h
    if u <= 1:
        return 60.0 * math.log(8 / u + u / 4)
    return 120 * math.pi / (u + 1.393 + 0.667 * math.log(u + 1.444))


def air_microstrip_width_ratio(z_ohm: float) -> float:
    """w/h of an air microstrip of impedance ``z_ohm`` (bisection; the impedance falls as w/h grows)."""
    lo, hi = 0.05, 20.0
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if air_microstrip_ohm(mid) > z_ohm else (lo, mid)
    return math.sqrt(lo * hi)


def synth_helix(f0_ghz: float, nt: int) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    C = 1.0 * lam  # circumference = 1 wavelength
    alpha = math.radians(PITCH_ANGLE_DEG)
    S = C * math.tan(alpha)
    wr = max(0.4, 0.008 * lam)
    h = max(1.0, 2.0 * wr)  # height of the matching strip above the ground plane
    z_match = math.sqrt(PORT_OHM * HELIX_OHM * C / lam)
    w = air_microstrip_width_ratio(z_match) * h
    cl, sl = C / lam, S / lam
    return {
        "wavelength_mm": lam,
        "circumference_mm": C,
        "radius_mm": C / (2 * math.pi),
        "pitch_mm": S,
        "pitch_angle_deg": math.degrees(alpha),
        "turns": float(nt),
        "wire_radius_mm": wr,
        "match_ohm": z_match,
        "match_height_mm": h,
        "match_width_mm": w,
        "ground_radius_mm": 0.45 * lam,
        "total_height_mm": h + (nt - 0.25) * S,
        "est_gain_dBi": 10 * math.log10(15 * cl**2 * nt * sl),
        "est_HPBW_deg": 52.0 / (cl * math.sqrt(nt * sl)),
    }
