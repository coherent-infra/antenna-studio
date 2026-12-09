"""Two-element MIMO: two inset-fed patches side by side (H-plane coupling) on one board."""

from __future__ import annotations

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ


def synth_mimo(f0_ghz: float, er: float, h_mm: float, notes: list[str] | None = None) -> dict[str, float]:
    d = dict(patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes))
    lam = C_MM_GHZ / f0_ghz
    d_min = d["patch_W_mm"] + 0.12 * lam
    d_max = 1.0 * lam
    d0 = min(max(0.5 * lam, d_min), d_max)
    d["spacing_mm"] = d0  # centre-to-centre
    d["spacing_min_mm"] = d_min
    d["spacing_max_mm"] = d_max
    d["sub_W_mm"] = d0 + d["patch_W_mm"] + 6 * h_mm
    return d
