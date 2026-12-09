"""Log-periodic dipole array (Carrel design) with a transposed boom feed.

``f0`` is the lower band edge; the target band is f0 to BAND_FACTOR·f0. Element count from
Carrel's active-region bandwidth B_ar = 1.1 + 7.7 (1 − τ)² cot α.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ

TAU = 0.88  # element scaling ratio
SIGMA = 0.15  # relative spacing
BAND_FACTOR = 2.0


def lpda_layout(f0_ghz: float) -> tuple[list[float], list[float], float]:
    """Half-lengths and axial positions (mm), longest first (z grows towards the apex), and α (rad)."""
    tau, sigma = TAU, SIGMA
    alpha = math.atan((1 - tau) / (4 * sigma))
    bar = 1.1 + 7.7 * (1 - tau) ** 2 / math.tan(alpha)
    n = math.ceil(1 + math.log(BAND_FACTOR * bar) / math.log(1 / tau))
    l1 = C_MM_GHZ / (4 * f0_ghz)  # quarter wavelength at the lower band edge
    half = [l1 * tau**i for i in range(n)]
    z = [0.0]
    for i in range(n - 1):
        z.append(z[-1] + 4 * sigma * half[i])  # spacing = 2·σ·(full element length)
    return half, z, alpha


def synth_lpda(f0_ghz: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    half, z, alpha = lpda_layout(f0_ghz)
    wb = max(1.0, lam / 150.0)  # square conductor cross-section
    z_front = z[-1] + max(2 * wb, 0.5 * half[-1])
    z_back = -max(2 * wb, 0.25 * half[0])
    return {
        "wavelength_mm": lam,
        "elements": float(len(half)),
        "tau": TAU,
        "sigma": SIGMA,
        "apex_half_angle_deg": math.degrees(alpha),
        "longest_len_mm": 2 * half[0],
        "shortest_len_mm": 2 * half[-1],
        "conductor_width_mm": wb,
        "boom_gap_mm": 0.5 * wb,
        "boom_front_mm": z_front,
        "boom_back_mm": z_back,
        "boom_len_mm": z_front - z_back,
    }
