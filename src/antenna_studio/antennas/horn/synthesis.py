"""Optimum-gain pyramidal horn on a standard rectangular waveguide.

Reference: C. A. Balanis, *Antenna Theory*, 4th ed., §13.4.3 (design equation in χ, solved here by
bracketing and bisection).
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.materials.waveguides import pick_waveguide

MAX_FLARE_HALF_ANGLE_DEG = 25.0
GAIN_RANGE_DBI = (10.0, 25.0)


def horn_dims(lam: float, a: float, b: float, gain_db: float) -> tuple[float, float, float, float, float]:
    """Aperture a1 × b1, axial length L, and slant radii ρe, ρh (all mm) of an optimum-gain horn."""
    G0 = 10 ** (gain_db / 10.0)

    def F(chi: float) -> float:
        lhs = (math.sqrt(2 * chi) - b / lam) ** 2 * (2 * chi - 1)
        t = (G0 / (2 * math.pi)) * math.sqrt(3 / (2 * math.pi)) / math.sqrt(chi) - a / lam
        return lhs - t**2 * (G0**2 / (6 * math.pi**3) / chi - 1)

    lo, hi = 0.5 + 1e-6, max(0.5 + 2e-6, G0**2 / (6 * math.pi**3) - 1e-6)
    n = 2000
    xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
    fs = [F(x) for x in xs]
    chi = None
    for i in range(n):
        if fs[i] <= 0 <= fs[i + 1]:
            lo_i, hi_i = xs[i], xs[i + 1]
            for _ in range(60):
                m = 0.5 * (lo_i + hi_i)
                if F(m) <= 0:
                    lo_i = m
                else:
                    hi_i = m
            chi = 0.5 * (lo_i + hi_i)
            break
    if chi is None:
        chi = xs[min(range(n + 1), key=lambda i: abs(fs[i]))]
    rho_e = chi * lam
    rho_h = G0**2 / (8 * math.pi**3) * lam / chi
    b1 = lam * math.sqrt(2 * chi)
    a1 = math.sqrt(3 * lam * rho_h)
    a1, b1 = max(a1, 1.2 * a), max(b1, 1.2 * b)
    pe = (b1 - b) * math.sqrt(max((rho_e / b1) ** 2 - 0.25, 1e-6))
    ph = (a1 - a) * math.sqrt(max((rho_h / a1) ** 2 - 0.25, 1e-6))
    L = 0.5 * (pe + ph)
    L = max(L, max(a1 - a, b1 - b) / (2 * math.tan(math.radians(MAX_FLARE_HALF_ANGLE_DEG))))
    return a1, b1, L, rho_e, rho_h


def synth_horn(f0_ghz: float, gain_db: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    wg = pick_waveguide(f0_ghz)
    a, b = wg.a_mm, wg.b_mm
    fc = C_MM_GHZ / (2 * a)
    lam_g = lam / math.sqrt(max(1 - (fc / f0_ghz) ** 2, 0.05))
    a1, b1, L, rho_e, rho_h = horn_dims(lam, a, b, gain_db)
    return {
        "wavelength_mm": lam,
        "cutoff_GHz": fc,
        "wg_a_mm": a,
        "wg_b_mm": b,
        "wg_len_mm": max(0.5 * lam_g, 10.0),
        "horn_a1_mm": a1,
        "horn_b1_mm": b1,
        "horn_len_mm": L,
        "rho_e_mm": rho_e,
        "rho_h_mm": rho_h,
        "design_gain_dBi": gain_db,
    }
