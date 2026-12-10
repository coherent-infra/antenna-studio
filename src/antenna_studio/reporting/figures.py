"""Report figures, in one style: measured data in the accent colour, reference lines in grey, units
on every axis. Each function writes a PNG and returns its path."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import numpy as np

from antenna_studio.assets import FONT_FAMILY, register_matplotlib
from antenna_studio.core.geometry import Box, Circle, Cylinder, Model, Polygon, Rectangle, WirePath
from antenna_studio.core.results import PortResponse
from antenna_studio.tuning.checks import num

INK = "#1f2933"
GREY = "#8a949e"
ACCENT = "#1d5c8c"
ACCENT_LIGHT = "#d6e4f0"
COPPER = "#b8733a"
DIELECTRIC = "#cfe0c3"
GROUND = "#9aa5b1"
PORT = "#c0392b"
WIDTH_IN = 6.4
DPI = 160

_RC: dict[str, Any] = {
    "font.family": [FONT_FAMILY, "DejaVu Sans"],  # DejaVu for the characters Poppins lacks (Greek, ≤)
    "font.size": 9,
    "axes.titlesize": 9,
    "axes.labelsize": 9,
    "axes.edgecolor": INK,
    "axes.labelcolor": INK,
    "axes.linewidth": 0.7,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.color": INK,
    "ytick.color": INK,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "grid.color": "#d5dade",
    "grid.linewidth": 0.6,
    "legend.fontsize": 8,
    "legend.frameon": False,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.08,
}


@contextlib.contextmanager
def _figure(height_in: float, rows: int = 1) -> Iterator[tuple[Any, Any]]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    register_matplotlib()
    with plt.rc_context(cast(Any, _RC)):  # matplotlib's stub types rc keys as literals
        fig, axes = plt.subplots(rows, 1, figsize=(WIDTH_IN, height_in), sharex=rows > 1)
        try:
            yield fig, axes
        finally:
            plt.close(fig)


def _save(fig: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI)
    return path


# ------------------------------------------------------------------ S11 and impedance
def s11_figure(resp: PortResponse, f0: float, path: Path, band: tuple[float, float] | None = None) -> Path:
    f, s = resp.f_ghz, resp.s11_db
    with _figure(2.8) as (fig, ax):
        if band is not None:
            ax.axvspan(band[0], band[1], color="#eef1f4", lw=0, label=f"target band {band[0]:g}–{band[1]:g} GHz")
        ax.fill_between(f, s, -10, where=s <= -10, color=ACCENT_LIGHT, lw=0, interpolate=True, label="below −10 dB")
        ax.plot(f, s, color=ACCENT, lw=1.6)
        ax.axhline(-10, color=GREY, lw=0.8, ls=":")
        ax.axvline(f0, color=GREY, lw=0.8, ls="--", label=f"f0 = {f0:g} GHz")
        fr, sm = resp.f_res_ghz, resp.s11_min_db  # the same refined minimum as the report's tables
        ax.plot([fr], [sm], "o", ms=4, color=ACCENT)
        ax.annotate(f"{num(sm)} dB at {fr:.4f} GHz", (fr, sm), xytext=(7, -1), textcoords="offset points",
                    fontsize=8, color=INK, va="center")  # fmt: skip
        ax.set_xlim(float(f[0]), float(f[-1]))
        ax.set_ylim(min(float(np.min(s)) - 3, -15), max(1.0, float(np.max(s)) + 1))
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("|S11| (dB)")
        ax.grid(True)
        ax.legend(loc="lower left")
        return _save(fig, path)


def impedance_figure(resp: PortResponse, f0: float, path: Path, z0: float = 50.0) -> Path | None:
    if resp.zin is None:
        return None
    f, z = resp.f_ghz, resp.zin
    with _figure(2.8) as (fig, ax):
        ax.plot(f, z.real, color=ACCENT, lw=1.6, label="Re Zin")
        ax.plot(f, z.imag, color=ACCENT, lw=1.2, ls="--", label="Im Zin")
        ax.axhline(z0, color=GREY, lw=0.8, ls=":", label=f"{z0:g} Ω")
        ax.axhline(0, color=GREY, lw=0.6)
        ax.axvline(f0, color=GREY, lw=0.8, ls="--")
        lo = max(float(np.percentile(z.imag, 2)), -6 * z0)
        hi = min(float(np.percentile(z.real, 98)), 12 * z0)
        ax.set_ylim(min(lo, -z0) * 1.1, max(hi, 2 * z0) * 1.1)
        ax.set_xlim(float(f[0]), float(f[-1]))
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("Input impedance (Ω)")
        ax.grid(True)
        ax.legend(loc="upper right", ncol=3)
        return _save(fig, path)


def tuning_figure(iterations: Sequence[Mapping[str, Any]], f0: float, path: Path) -> Path | None:
    if len(iterations) < 2:
        return None
    n = np.arange(1, len(iterations) + 1)
    fr = [it.get("f_res_ghz") for it in iterations]
    s0 = [it.get("s11_at_f0_db") for it in iterations]
    with _figure(3.4, rows=2) as (fig, (a1, a2)):
        a1.plot(n, fr, "o-", color=ACCENT, lw=1.2, ms=3.5)
        a1.axhline(f0, color=GREY, lw=0.8, ls="--")
        a1.set_ylabel("S11 min at (GHz)")
        a1.grid(True)
        if any(v is not None for v in s0):
            a2.plot(n, [np.nan if v is None else v for v in s0], "o-", color=ACCENT, lw=1.2, ms=3.5)
        a2.axhline(-10, color=GREY, lw=0.8, ls=":")
        a2.set_ylabel(f"S11 at {f0:g} GHz (dB)")
        a2.set_xlabel("Solve")
        a2.set_xticks(n if len(n) <= 25 else n[:: max(1, len(n) // 12)])
        a2.grid(True)
        fig.align_ylabels((a1, a2))
        return _save(fig, path)


# ------------------------------------------------------------------ geometry
_PLANES = ((0, 1), (0, 2), (1, 2))


def view_axes(model: Model, values: Mapping[str, float]) -> tuple[int, int]:
    """The two axes of the plane the model is largest in (its top view for planar antennas)."""
    lo, hi = model.bounds(**dict(values))
    ext = [hi[i] - lo[i] for i in range(3)]
    i, j = max(_PLANES, key=lambda p: ext[p[0]] * ext[p[1]] + 1e-9 * (p == (0, 1)))
    if ext[j] > 2.5 * ext[i]:  # a slender model (a wire antenna) lies along the page, not up it
        return j, i
    return i, j


def _outline(model: Model, shape: Any, vals: Mapping[str, float], ij: tuple[int, int]) -> list[tuple[float, float]]:
    i, j = ij
    if isinstance(shape, Polygon):
        return [(p[i], p[j]) for p in model.points(shape, vals)]
    if isinstance(shape, Rectangle | Box):
        a, b = model.points(shape, vals)
        return [(a[i], a[j]), (b[i], a[j]), (b[i], b[j]), (a[i], b[j])]
    return []


def geometry_figure(model: Model, values: Mapping[str, float], path: Path) -> tuple[Path, str]:
    """Projection of the final model on its largest plane. Returns the file and the plane's name."""
    from matplotlib.patches import Circle as CirclePatch
    from matplotlib.patches import Polygon as PolygonPatch

    base = {k: v for k, v in values.items() if k in {x.name for x in model.variables if x.expr is None}}
    vals = model.values(**base)  # derived variables follow from the base ones
    ij = view_axes(model, base)
    normal = ({0, 1, 2} - set(ij)).pop()
    port_sheets = {p.sheet for p in model.ports}
    cut_away = {t for c in model.cuts for t in c.tools}  # drawn as openings in what they cut
    has_dielectric = any(isinstance(s, Box) and s.material not in ("pec", "air") for s in model.shapes)

    def level(shape: Any) -> tuple[float, int, int]:
        """Lowest first; at one height solids, then sheets, then the openings cut in them."""
        pts = model.points(shape, vals)
        return (max(p[normal] for p in pts), 0 if isinstance(shape, Box | Cylinder) else 1, shape.name in cut_away)

    lo, hi = model.bounds(**base)
    span = max(hi[ij[0]] - lo[ij[0]], hi[ij[1]] - lo[ij[1]])
    aspect = (hi[ij[1]] - lo[ij[1]]) / max(hi[ij[0]] - lo[ij[0]], 1e-9)
    height = min(max(WIDTH_IN * aspect * 0.8, 2.4), 6.0)
    with _figure(height) as (fig, ax):
        legend: dict[str, Any] = {}
        for shape in sorted(model.shapes, key=level):
            conductor = (
                getattr(shape, "conductor", False)
                or getattr(shape, "material", "") == "pec"
                or isinstance(shape, WirePath)
            )
            is_port = shape.name in port_sheets
            if isinstance(shape, Box) and shape.material in ("air", "vacuum"):
                continue
            if shape.name in cut_away:
                colour, role = (DIELECTRIC if has_dielectric else "white"), "opening"
            elif is_port:
                colour, role = PORT, "port"
            elif conductor:
                colour, role = (GROUND, "ground") if "ground" in shape.name.lower() else (COPPER, "conductor")
            else:
                colour, role = DIELECTRIC, "dielectric"
            if isinstance(shape, WirePath):
                pts = [model.points(Polygon("w", (p,)), vals)[0] for p in shape.points]
                (line,) = ax.plot([p[ij[0]] for p in pts], [p[ij[1]] for p in pts], color=colour, lw=2.2,
                                  solid_capstyle="round")  # fmt: skip
                legend.setdefault(role, line)
                continue
            if isinstance(shape, Circle | Cylinder):
                c = model.points(shape, vals)
                cx, cy = (c[0][ij[0]] + c[1][ij[0]]) / 2, (c[0][ij[1]] + c[1][ij[1]]) / 2
                rx, ry = (c[1][ij[0]] - c[0][ij[0]]) / 2, (c[1][ij[1]] - c[0][ij[1]]) / 2
                if min(rx, ry) < 1e-6 * span or abs(rx - ry) > 1e-6 * span:  # seen edge-on: a bar
                    patch: Any = PolygonPatch(
                        [(cx - rx, cy - ry), (cx + rx, cy - ry), (cx + rx, cy + ry), (cx - rx, cy + ry)],
                        closed=True, facecolor=colour, edgecolor=colour, lw=0.8,
                    )  # fmt: skip
                else:
                    patch = CirclePatch((cx, cy), rx, facecolor=colour, edgecolor=INK, lw=0.5)
                ax.add_patch(patch)
                legend.setdefault(role, patch)
                continue
            pts2 = _outline(model, shape, vals, ij)
            if not pts2:
                continue
            xs, ys = [p[0] for p in pts2], [p[1] for p in pts2]
            flat = min(max(xs) - min(xs), max(ys) - min(ys)) < 1e-6 * span
            if flat:  # a sheet seen edge-on
                (line,) = ax.plot(xs, ys, color=colour, lw=2.0)
                legend.setdefault(role, line)
                continue
            alpha = 0.55 if role == "dielectric" else 1.0
            patch = PolygonPatch(pts2, closed=True, facecolor=colour, edgecolor=INK, lw=0.5, alpha=alpha)
            ax.add_patch(patch)
            if role != "opening":
                legend.setdefault(role, patch)
            for hole in getattr(shape, "holes", ()):
                hp = [(p[ij[0]], p[ij[1]]) for p in model.points(Polygon("h", hole), vals)]
                bg = DIELECTRIC if has_dielectric else "white"
                ax.add_patch(PolygonPatch(hp, closed=True, facecolor=bg, edgecolor=INK, lw=0.5))
        pad = 0.04 * span
        ax.set_xlim(lo[ij[0]] - pad, hi[ij[0]] + pad)
        ax.set_ylim(lo[ij[1]] - pad, hi[ij[1]] + pad)
        ax.set_aspect("equal")
        names = ("xyz"[ij[0]], "xyz"[ij[1]])
        ax.set_xlabel(f"{names[0]} (mm)")
        ax.set_ylabel(f"{names[1]} (mm)")
        ax.grid(True, alpha=0.5)
        order = [k for k in ("conductor", "ground", "dielectric", "port") if k in legend]
        ax.legend([legend[k] for k in order], order, loc="upper left", bbox_to_anchor=(1.01, 1.0))
        return _save(fig, path), f"{names[0]}–{names[1]}"
