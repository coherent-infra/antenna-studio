"""Frequency-dependent dielectrics: the Djordjevic-Sarkar model.

A board's permittivity and loss tangent are quoted at one frequency, but they drift with
frequency (FR4: about 4.4 at 1 GHz, nearer 4.2 at 6 GHz). The Djordjevic-Sarkar model ("wideband
Debye") turns the two quoted values into causal curves over frequency. It is the model HFSS
offers for circuit boards.

The formulas here are the ones PyAEDT writes into HFSS
(``Material.set_djordjevic_sarkar_model``), with its defaults: a high corner frequency of
159.15 GHz and a DC conductivity of 1e-12 S/m. So the values the app uses for synthesis and
reports are the values HFSS solves with.
"""

from __future__ import annotations

import math

F_HIGH_HZ = 159.15494e9  # high corner frequency
SIGMA_DC = 1e-12  # S/m
E0 = 8.8541878128e-12  # F/m


def djordjevic_sarkar(er: float, tand: float, f_spec_ghz: float, f_ghz: float) -> tuple[float, float]:
    """``(er, tand)`` at ``f_ghz`` of a board whose ``er`` and ``tand`` are quoted at ``f_spec_ghz``.

    A lossless board (``tand == 0``) does not disperse in this model: its values come back unchanged.
    """
    if f_spec_ghz <= 0 or f_ghz <= 0:
        raise ValueError("frequencies must be positive")
    if tand == 0:
        return er, 0.0
    f1, f = f_spec_ghz * 1e9, f_ghz * 1e9
    k = (er * tand - SIGMA_DC / (2 * math.pi * f1 * E0)) / math.atan(F_HIGH_HZ / f1)
    eps_inf = er - k / 2 * math.log(F_HIGH_HZ**2 / f1**2 + 1)
    f_low = F_HIGH_HZ / math.exp(10 * tand * eps_inf / k)
    er_f = eps_inf + k / 2 * math.log((F_HIGH_HZ**2 + f**2) / (f_low**2 + f**2))
    sigma = SIGMA_DC + 2 * math.pi * f * E0 * k * (math.atan(f / f_low) - math.atan(f / F_HIGH_HZ))
    return er_f, sigma / (2 * math.pi * f * E0 * er_f)
