"""HFSS-ready model of the log-periodic dipole array (free space, square PEC conductors).

Two parallel booms run along z with a gap ``lp_kg*lp_w`` between them (side by side in y);
each is united with its arms into one conductor. Each
dipole's two arms leave from opposite booms along +x and -x; neighbouring elements alternate
booms (the transposed feed). The apex (shortest element, the feed point) is at z = 0 and the array
grows towards -z, so the port across the boom gap at the apex stays put when the size scale
``lp_s`` changes. ``lp_s`` is a length (1 mm = as synthesized) so every coordinate stays a length.
"""

from __future__ import annotations

from antenna_studio.antennas.lpda.synthesis import BAND_FACTOR, lpda_layout
from antenna_studio.core.geometry import PEC, Box, LumpedPort, Model, Rectangle, SolvePlan, Variable
from antenna_studio.core.models import SynthesisResult


def lpda_plan(f0_ghz: float) -> SolvePlan:
    top = BAND_FACTOR * f0_ghz
    return SolvePlan(f_adapt_ghz=0.75 * top, sweep_start_ghz=0.8 * f0_ghz, sweep_stop_ghz=1.1 * top, sweep_points=141)


def build_model(f0_ghz: float, d: SynthesisResult) -> Model:
    half, z, _ = lpda_layout(f0_ghz)
    zf, zb = d["boom_front_mm"], d["boom_back_mm"]
    variables = (
        Variable("lp_s", 1.0, description="size scale (1 = as synthesized; sets the lower band edge)"),
        Variable("lp_w", d["conductor_width_mm"], description="square conductor width"),
        Variable("lp_kg", d["boom_gap_mm"] / d["conductor_width_mm"], unit="", description="boom gap / width"),
    )
    gap = "lp_kg*lp_w"
    y0 = {"A": f"{gap}/2", "B": f"-{gap}/2 - lp_w"}

    def zs(v: float) -> str:  # a synthesized axial position, measured from the boom front
        return f"lp_s*({v - zf:.4f})"

    shapes: list = [
        Box("BoomA", ("-lp_w/2", y0["A"], zs(zb)), ("lp_w", "lp_w", f"lp_s*{zf - zb:.4f}"), PEC),
        Box("BoomB", ("-lp_w/2", y0["B"], zs(zb)), ("lp_w", "lp_w", f"lp_s*{zf - zb:.4f}"), PEC),
    ]
    groups: dict[str, list[str]] = {"A": ["BoomA"], "B": ["BoomB"]}
    for i, (li, zi) in enumerate(zip(half, z, strict=True), start=1):
        right, left = ("A", "B") if i % 2 else ("B", "A")
        groups[right].append(f"Arm{i}R")
        groups[left].append(f"Arm{i}L")
        length = f"lp_s*{li:.4f}"
        shapes.append(Box(f"Arm{i}R", (0, y0[right], f"{zs(zi)} - lp_w/2"), (length, "lp_w", "lp_w"), PEC))
        shapes.append(Box(f"Arm{i}L", (f"-{length}", y0[left], f"{zs(zi)} - lp_w/2"), (length, "lp_w", "lp_w"), PEC))
    shapes.append(Rectangle("PortSheet", "XY", ("-lp_w/2", f"-{gap}/2", 0), ("lp_w", gap), conductor=False))
    port = LumpedPort("P1", "PortSheet", (0, f"-{gap}/2", 0), (0, f"{gap}/2", 0))
    return Model(
        name="lpda",
        variables=variables,
        shapes=tuple(shapes),
        ports=(port,),
        plan=lpda_plan(f0_ghz),
        notes=d.notes,
        merge=(tuple(groups["A"]), tuple(groups["B"])),  # arms overlap their boom: one conductor per boom
    )
