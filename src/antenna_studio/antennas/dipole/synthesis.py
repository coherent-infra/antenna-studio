"""Half-wave dipole, as a wire in free space or as a printed strip on a substrate."""

from __future__ import annotations

from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.transmission_lines import strip_eps_eff


def wire_params(f0_ghz: float) -> tuple[float, float, float]:
    """(wavelength, wire radius, feed gap) in mm, shared by the free-space wire antennas."""
    lam = C_MM_GHZ / f0_ghz
    return lam, max(0.15, lam / 200.0), max(1.0, lam / 100.0)


def synth_dipole(f0_ghz: float) -> dict[str, float]:
    lam, r, gap = wire_params(f0_ghz)
    total = 0.475 * lam  # end effect of a finite-radius wire shortens it from λ/2
    return {
        "wavelength_mm": lam,
        "dipole_total_mm": total,
        "arm_mm": (total - gap) / 2,
        "wire_radius_mm": r,
        "feed_gap_mm": gap,
    }


def synth_printed_dipole(f0_ghz: float, er: float, h_mm: float) -> dict[str, float]:
    lam = C_MM_GHZ / f0_ghz
    gap = max(1.0, lam / 100.0)
    ee = strip_eps_eff(er, h_mm, lam)
    total = 0.475 * lam / ee**0.5
    return {
        "wavelength_mm": lam,
        "eps_eff_estimate": ee,
        "dipole_total_mm": total,
        "arm_mm": (total - gap) / 2,
        "strip_width_mm": max(0.4, lam / 60.0),
        "feed_gap_mm": gap,
        "sub_X_mm": 0.25 * lam,
        "sub_Y_mm": total + 0.1 * lam,
    }
