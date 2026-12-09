"""Physical constants used everywhere.

There is exactly one value of the speed of light in the package, the exact SI value; every
formula uses the constants below (never a rounded 3e8).
"""

from __future__ import annotations

C0_M_S: float = 299_792_458.0
"""Speed of light in vacuum (m/s), exact by definition of the metre."""

C_MM_GHZ: float = C0_M_S * 1e-6
"""Speed of light in mm·GHz, so that wavelength_mm = C_MM_GHZ / f_GHz (= 299.792458)."""

Z0_OHM: float = 50.0
"""Reference impedance of every port unless an antenna says otherwise."""

ETA0_OHM: float = 376.730313412
"""Impedance of free space (ohm), CODATA 2018."""

INSET_GAP_MM: float = 1.0
"""Gap on each side of the feed line inside an inset notch (mm)."""


def wavelength_mm(f_ghz: float) -> float:
    """Free-space wavelength in mm at ``f_ghz`` GHz."""
    if f_ghz <= 0:
        raise ValueError(f"frequency must be > 0 GHz, got {f_ghz}")
    return C_MM_GHZ / f_ghz
