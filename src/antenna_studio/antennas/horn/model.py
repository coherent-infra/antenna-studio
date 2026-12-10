"""HFSS-ready model of the pyramidal horn (PEC walls in free space).

A rectangular waveguide (wg_a x wg_b) runs from the wave port at z = -wg_L to the throat at z = 0,
where the flare opens to the aperture (hn_a1 x hn_b1) at z = hn_L. The walls are perfect-conductor
sheets; a PEC plug closes the guide behind the port, so the port has the solve region on one side
only. The port excites TE10 (E along y); S11 is referenced to the mode's own impedance.
"""

from __future__ import annotations

from antenna_studio.core.geometry import PEC, Box, Model, Polygon, Rectangle, SolvePlan, Variable, WavePort
from antenna_studio.core.models import SynthesisResult

PLUG_MM = 5.0


def horn_plan(f0_ghz: float) -> SolvePlan:
    return SolvePlan(f_adapt_ghz=f0_ghz, sweep_start_ghz=0.85 * f0_ghz, sweep_stop_ghz=1.15 * f0_ghz, sweep_points=61)


def _quad(name: str, a: tuple, b: tuple, c: tuple, e: tuple) -> Polygon:
    return Polygon(name, (a, b, c, e))


def build_model(f0_ghz: float, d: SynthesisResult) -> Model:
    variables = (
        Variable("wg_a", d["wg_a_mm"], description="waveguide width"),
        Variable("wg_b", d["wg_b_mm"], description="waveguide height"),
        Variable("wg_L", d["wg_len_mm"], description="waveguide length"),
        Variable("hn_a1", d["horn_a1_mm"], description="aperture width (H plane; sets the gain)"),
        Variable("hn_b1", d["horn_b1_mm"], description="aperture height (E plane; sets the gain)"),
        Variable("hn_L", d["horn_len_mm"], description="flare length (sets the match)"),
        Variable("plug", PLUG_MM, description="PEC plug behind the port"),
    )
    xa, ya, xm, ym = "wg_a/2", "wg_b/2", "hn_a1/2", "hn_b1/2"
    back, throat, mouth = "-wg_L", 0, "hn_L"
    walls = (
        _quad("GuideTop", (f"-{xa}", ya, back), (xa, ya, back), (xa, ya, throat), (f"-{xa}", ya, throat)),
        _quad("GuideBot", (f"-{xa}", f"-{ya}", back), (xa, f"-{ya}", back), (xa, f"-{ya}", throat),
              (f"-{xa}", f"-{ya}", throat)),
        _quad("GuideLeft", (f"-{xa}", f"-{ya}", back), (f"-{xa}", ya, back), (f"-{xa}", ya, throat),
              (f"-{xa}", f"-{ya}", throat)),
        _quad("GuideRight", (xa, f"-{ya}", back), (xa, ya, back), (xa, ya, throat), (xa, f"-{ya}", throat)),
        _quad("FlareTop", (f"-{xa}", ya, throat), (xa, ya, throat), (xm, ym, mouth), (f"-{xm}", ym, mouth)),
        _quad("FlareBot", (f"-{xa}", f"-{ya}", throat), (xa, f"-{ya}", throat), (xm, f"-{ym}", mouth),
              (f"-{xm}", f"-{ym}", mouth)),
        _quad("FlareLeft", (f"-{xa}", f"-{ya}", throat), (f"-{xa}", ya, throat), (f"-{xm}", ym, mouth),
              (f"-{xm}", f"-{ym}", mouth)),
        _quad("FlareRight", (xa, f"-{ya}", throat), (xa, ya, throat), (xm, ym, mouth), (xm, f"-{ym}", mouth)),
    )  # fmt: skip
    return Model(
        name="horn",
        variables=variables,
        shapes=(
            *walls,
            Rectangle("PortSheet", "XY", (f"-{xa}", f"-{ya}", back), ("wg_a", "wg_b"), conductor=False),
            Box("PortPlug", (f"-{xa}", f"-{ya}", "-wg_L - plug"), ("wg_a", "wg_b", "plug"), PEC),
        ),
        ports=(WavePort("P1", "PortSheet", (0, f"-{ya}", back), (0, ya, back)),),
        plan=horn_plan(f0_ghz),
        notes=d.notes,
    )
