"""EBG / metasurface patch: inset-fed patch framed by rings of periodic square cells."""

from __future__ import annotations

import math
from typing import Any

from antenna_studio.antennas.patch.synthesis import patch_synthesis
from antenna_studio.constants import C_MM_GHZ

GAP_RANGE = (0.5, 2.0)  # cell gap range, as multiples of the starting gap (tuning limits)


def synth_ebg_patch(f0_ghz: float, er: float, h_mm: float, notes: list[str] | None = None) -> dict[str, float]:
    d = dict(patch_synthesis(f0_ghz * 1e9, er, h_mm, notes=notes))
    lam_g = C_MM_GHZ / f0_ghz / math.sqrt(d["eps_eff"])
    a = 0.13 * lam_g  # cell side
    g0 = max(0.6, 0.12 * a)  # gap between cells (tuned)
    c = max(2.5, 0.06 * lam_g)  # clearance, patch edge to first cell
    rings = 2
    ext = c + rings * (a + GAP_RANGE[1] * g0)  # frame depth with the widest allowed gap
    d["ebg_cell_mm"] = a
    d["ebg_gap_mm"] = g0
    d["ebg_clearance_mm"] = c
    d["ebg_rings"] = float(rings)
    d["ebg_pitch_mm"] = a + g0
    d["ebg_extent_mm"] = ext
    d["feed_len_mm"] = max(d["feed_len_mm"], ext + 3.0)  # the frame must fit beside the feed line
    d["sub_W_mm"] = d["patch_W_mm"] + 2 * ext + 6 * h_mm
    d["ebg_cells"] = float(len(ebg_cells_nominal(d)))
    return d


def ebg_structure(d: dict[str, float]) -> dict[str, Any]:
    """Cell grid of the frame: side columns, and top / bottom rows (the bottom ones skip the feed)."""
    a, g, c = d["ebg_cell_mm"], d["ebg_gap_mm"], d["ebg_clearance_mm"]
    p = a + g
    W, L, fw = d["patch_W_mm"], d["patch_L_mm"], d["feed_width_mm"]
    n_tb = max(2, int((W + 2 * c + g) // p))
    nrow = max(1, int((L + g) // p))
    u = [i - (n_tb - 1) / 2.0 for i in range(n_tb)]
    bottom = [i for i, ui in enumerate(u) if abs(ui) * p - a / 2 >= fw / 2 + c]
    return {"R": int(d["ebg_rings"]), "n_tb": n_tb, "nrow": nrow, "u": u, "bottom": bottom}


def ebg_cells_nominal(d: dict[str, float], g: float | None = None) -> list[tuple[float, float, float, float]]:
    """Cell rectangles (x0, y0, x1, y1) in mm at the starting dimensions."""
    a, c = d["ebg_cell_mm"], d["ebg_clearance_mm"]
    g = d["ebg_gap_mm"] if g is None else g
    p = a + g
    W, L = d["patch_W_mm"], d["patch_L_mm"]
    st = ebg_structure(d)
    cells = []
    for k in range(st["R"]):
        for j in range(st["nrow"]):
            yc = L / 2 + (j - (st["nrow"] - 1) / 2.0) * p
            for x0 in (W / 2 + c + k * p, -W / 2 - c - k * p - a):
                cells.append((x0, yc - a / 2, x0 + a, yc + a / 2))
        for i, ui in enumerate(st["u"]):
            xc = ui * p
            cells.append((xc - a / 2, L + c + k * p, xc + a / 2, L + c + k * p + a))
            if i in st["bottom"]:
                cells.append((xc - a / 2, -c - k * p - a, xc + a / 2, -c - k * p))
    return cells
