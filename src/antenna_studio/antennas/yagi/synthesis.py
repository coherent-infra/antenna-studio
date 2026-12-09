"""Yagi-Uda: reflector, driven dipole and N directors; wire or printed."""

from __future__ import annotations

import math

from antenna_studio.antennas.dipole.synthesis import wire_params
from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import strip_eps_eff


def synth_yagi(f0_ghz: float, n_dir: int) -> dict[str, float]:
    lam, r, gap = wire_params(f0_ghz)
    drv = 0.46 * lam
    return {
        "wavelength_mm": lam,
        "driven_len_mm": drv,
        "reflector_len_mm": 1.07 * drv,
        "director1_len_mm": 0.957 * drv,
        "reflector_dist_mm": 0.25 * lam,
        "director_dist_mm": 0.30 * lam,
        "directors": n_dir,
        "boom_len_mm": 0.25 * lam + n_dir * 0.30 * lam,
        "wire_radius_mm": r,
        "feed_gap_mm": gap,
    }


def synth_printed_yagi(f0_ghz: float, er: float, h_mm: float, n_dir: int) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    gap = max(1.0, lam / 100.0)
    ee = strip_eps_eff(er, h_mm, lam)
    drv = 0.46 * lam / math.sqrt(ee)
    return {
        "wavelength_mm": lam,
        "eps_eff_estimate": ee,
        "driven_len_mm": drv,
        "reflector_len_mm": 1.07 * drv,
        "director1_len_mm": 0.957 * drv,
        "reflector_dist_mm": 0.25 * lam,
        "director_dist_mm": 0.30 * lam,
        "directors": n_dir,
        "boom_len_mm": 0.25 * lam + n_dir * 0.30 * lam,
        "strip_width_mm": max(0.4, lam / 60.0),
        "feed_gap_mm": gap,
        "margin_mm": 0.05 * lam,
    }
