"""Wideband U-slot patch: a probe-fed patch on a thick, low-permittivity board with a U-shaped slot.

The U-slot technique (Huynh and Lee; design procedure after Weigand et al., IEEE TAP 2003) needs
a thick substrate, about 0.06 lambda0 / sqrt(er) or more, fed by a probe: the probe's inductance
on a thick board is what the slot's capacitance compensates. Two resonances then make one band:

- the patch mode, set by the patch length, placed near the top of the band;
- the U-slot mode, where the path around the slot (two arms plus the base, less two slot widths)
  is half a wavelength in the effective medium, placed near the bottom of the band.

The U sits on the patch's centre line with its base towards the lower edge and its arms open
towards the upper edge; the probe is on the centre line at the open end of the arms, near the patch
centre, where the input resistance is near 50 ohm. On a thick board the probe's inductance is what
limits the band, so the probe is thick (radius about 0.37 h, a post or tube rather than an SMA pin).
Lengths in mm.
"""

from __future__ import annotations

import math

from antenna_studio.constants import C_MM_GHZ

PATCH_RATIO = 1.07  # patch-mode resonance / f0
SLOT_RATIO = 0.92  # U-slot-mode resonance / f0
FEED_FRAC = 1.0  # probe position from the base of the U towards the arm ends
PROBE_H = 0.37  # probe radius / board thickness: keeps the probe's reactance down on a thick board
THICK_LAMBDA = 0.08  # recommended h / lambda0 (Huynh and Lee; Weigand et al.)
# Calibrated in HFSS (AEDT 2025 R2 Student, 2026-12-11) on 5.8 GHz, 4.5 mm foam (er 1.07): with the
# probe at the U's open end, a patch and U 4.5 % wider than the closed-form estimates centre a 17 %
# band (S11 <= -10 dB from 5.36 to 6.36 GHz) on f0.
WIDTH_K = 1.045
SLOT_PATH_K = 0.954


def recommended_h_mm(f0_ghz: float, er: float) -> float:
    return THICK_LAMBDA * C_MM_GHZ / f0_ghz


def _eps_eff(er: float, h: float, w: float) -> float:
    return (er + 1) / 2 + (er - 1) / 2 * (1 + 12 * h / w) ** -0.5


def _delta_l(eps: float, h: float, w: float) -> float:
    return 0.412 * h * ((eps + 0.3) * (w / h + 0.264)) / ((eps - 0.258) * (w / h + 0.8))


def fringe_mm(er: float, h: float, w: float) -> float:
    """Fringing extension of each radiating edge of a patch ``w`` wide on a board ``h`` thick."""
    return _delta_l(_eps_eff(er, h, w), h, w)


def synth_uslot_patch(
    f0_ghz: float, er: float, h_mm: float, bw_pct: float = 15.0, notes: list[str] | None = None
) -> dict[str, float]:
    notes = notes if notes is not None else []
    lam0 = C_MM_GHZ / f0_ghz
    h_rec = recommended_h_mm(f0_ghz, er)
    if h_mm < h_rec:
        notes.append(
            f"U-slot: the board is thin for this technique ({h_mm:g} mm; about {h_rec:.2g} mm, 0.08 of a "
            f"wavelength, or more is recommended at {f0_ghz:g} GHz). Expect a narrower band than {bw_pct:g}%; a "
            "thick low-permittivity board (foam, PTFE) gives the wide band the U-slot is used for."
        )
    if er > 4:
        notes.append("U-slot: a low-permittivity board (er below about 3) gives a much wider band.")

    w = WIDTH_K * C_MM_GHZ / (2 * f0_ghz) * math.sqrt(2 / (er + 1))
    eps = _eps_eff(er, h_mm, w)
    length = C_MM_GHZ / (2 * PATCH_RATIO * f0_ghz * math.sqrt(eps)) - 2 * _delta_l(eps, h_mm, w)

    t = max(0.5, 0.015 * lam0)  # slot width
    ws = 0.5 * w  # outer width of the U (its base)
    path = SLOT_PATH_K * C_MM_GHZ / (2 * SLOT_RATIO * f0_ghz * math.sqrt(eps))  # 2 arms + base - 2 t
    ls = (path - ws + 2 * t) / 2  # outer arm length
    yb = 0.18 * length  # outer edge of the base, from the lower patch edge
    if yb + ls > 0.92 * length:  # keep the arms inside the patch
        ls = 0.92 * length - yb
        notes.append("U-slot: the slot arms were shortened to stay inside the patch; tuning sets their length.")

    r_probe = PROBE_H * h_mm
    return {
        "patch_W_mm": w,
        "patch_L_mm": length,
        "eps_eff": eps,
        "fringe_mm": _delta_l(eps, h_mm, w),
        "slot_width_mm": t,
        "slot_base_mm": ws,
        "slot_arm_mm": ls,
        "slot_base_y_mm": yb,
        "feed_frac": FEED_FRAC,
        "feed_y_mm": yb + t + FEED_FRAC * (ls - t),
        "probe_radius_mm": r_probe,
        "ground_margin_mm": max(3 * h_mm, 0.15 * lam0),
        "h_recommended_mm": h_rec,
        "band_low_ghz": f0_ghz * (1 - bw_pct / 200),
        "band_high_ghz": f0_ghz * (1 + bw_pct / 200),
    }
