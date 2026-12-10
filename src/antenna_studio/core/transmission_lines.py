"""Closed-form transmission-line models used by the synthesis routines.

References
----------
* E. O. Hammerstad, "Equations for microstrip circuit design", 5th EuMC, 1975 (width synthesis,
  effective permittivity, open-end extension).
* K. C. Gupta, R. Garg, I. Bahl, P. Bhartia, *Microstrip Lines and Slotlines*, 2nd ed., 1996
  (slotline wavelength).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from antenna_studio.constants import C_MM_GHZ, Z0_OHM


def microstrip_width_mm(er: float, h_mm: float, z0: float = Z0_OHM) -> float:
    """Strip width (mm) of a microstrip line of impedance ``z0`` (Hammerstad synthesis)."""
    a = z0 / 60 * math.sqrt((er + 1) / 2) + (er - 1) / (er + 1) * (0.23 + 0.11 / er)
    wh = 8 * math.exp(a) / (math.exp(2 * a) - 2)
    if wh > 2:
        b = 377 * math.pi / (2 * z0 * math.sqrt(er))
        wh = (2 / math.pi) * (b - 1 - math.log(2 * b - 1) + (er - 1) / (2 * er) * (math.log(b - 1) + 0.39 - 0.61 / er))
    return wh * h_mm


def eps_eff_ms(wh: float, er: float) -> float:
    """Effective permittivity of a microstrip line of width/height ratio ``wh``."""
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 12 / wh) ** -0.5
    if wh < 1:
        ee += (er - 1) / 2 * 0.04 * (1 - wh) ** 2
    return ee


def open_end_ext(wh: float, ee: float, h: float) -> float:
    """Open-end length extension ΔL of a microstrip line (same unit as ``h``)."""
    return 0.412 * h * ((ee + 0.3) * (wh + 0.264)) / ((ee - 0.258) * (wh + 0.8))


def strip_eps_eff(er: float, h_mm: float, lam_mm: float) -> float:
    """Rough effective permittivity of a strip on a finite slab with no ground plane."""
    q = h_mm / (h_mm + 0.04 * lam_mm)
    return 1 + 0.5 * (er - 1) * q


def slotline_ratio(er: float, w_mm: float, h_mm: float, lam_mm: float) -> float:
    """λ_slot / λ0 of a slotline (Gupta et al. closed forms), clamped to [0.45, 0.98].

    A slot on a thin board sees far less than (εr + 1) / 2.
    """
    wh, hl, wl = w_mm / h_mm, h_mm / lam_mm, min(w_mm / lam_mm, 0.08)
    if er <= 3.8:
        r = (
            1.045
            - 0.365 * math.log(er)
            + 6.3 * wh * er**0.945 / (238.64 + 100 * wh)
            - (0.148 - 8.81 * (er + 0.95) / (100 * er)) * math.log(hl)
        )
    else:
        r = (
            0.9217
            - 0.277 * math.log(er)
            + 0.0322 * wh * math.sqrt(er / (wh + 0.435))
            - 0.01 * math.log(hl) * (4.6 - 3.65 / (er**2 * math.sqrt(wl) * (9.06 - 100 * wl)))
        )
    return min(max(r, 0.45), 0.98)


def microstrip_z_ohm(er: float, h_mm: float, w_mm: float) -> float:
    """Impedance of a microstrip line of width ``w_mm``: the inverse of ``microstrip_width_mm``."""
    lo, hi = 1.0, 300.0  # width falls as impedance rises
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if microstrip_width_mm(er, h_mm, mid) > w_mm:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def line_input_z(z_load: Any, f_ghz: Any, length_mm: float, eps_eff: float, z0: float) -> Any:
    """Impedance at the near end of a lossless line terminated in ``z_load`` (arrays welcome)."""
    t = np.tan(2 * np.pi * np.asarray(f_ghz) * math.sqrt(eps_eff) / C_MM_GHZ * length_mm)
    return z0 * (z_load + 1j * z0 * t) / (z0 + 1j * z_load * t)


def deembed(z_in: Any, f_ghz: Any, length_mm: float, eps_eff: float, z0: float = Z0_OHM) -> Any:
    """Load impedance at the far end of a lossless line, from the impedance at its near end."""
    t = np.tan(2 * np.pi * np.asarray(f_ghz) * math.sqrt(eps_eff) / C_MM_GHZ * length_mm)
    return z0 * (z_in - 1j * z0 * t) / (z0 - 1j * z_in * t)
