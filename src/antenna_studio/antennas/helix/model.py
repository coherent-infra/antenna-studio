"""HFSS-ready model of the axial-mode helix over a round ground plane.

The wire starts at the feed point, the origin: a short riser from the port (z = 0 .. feed_h) up to
the first-turn height ``hx_gap``, then a right-handed helix (counter-clockwise rising along +z,
so RHCP towards +z) of radius ``hx_s*R0`` and pitch ``hx_p*hx_s*S0`` around the axis x = 0,
y = -radius. The port and riser do not move when the size, pitch or first-turn height change.
``hx_s`` is a length (1 mm = as synthesized) so every coordinate stays a length.
"""

from __future__ import annotations

import math

from antenna_studio.core.geometry import Circle, LumpedPort, Model, Rectangle, SolvePlan, Variable, WirePath
from antenna_studio.core.models import SynthesisResult

SEGMENTS_PER_TURN = 16
FEED_H_MM = 1.0


def helix_plan(f0_ghz: float) -> SolvePlan:
    """Mesh at f0; a sweep that keeps fields, for the boresight axial ratio over frequency."""
    return SolvePlan(
        f_adapt_ghz=f0_ghz, sweep_start_ghz=0.75 * f0_ghz, sweep_stop_ghz=1.25 * f0_ghz, sweep_points=101,
        sweep_fields=True,
    )  # fmt: skip


def build_model(f0_ghz: float, d: SynthesisResult, turns: int) -> Model:
    r0, s0 = d["radius_mm"], d["pitch_mm"]
    variables = (
        Variable("hx_s", 1.0, description="size scale (1 = as synthesized; sets the frequency)"),
        Variable("hx_p", 1.0, unit="", description="pitch factor (sets the axial ratio)"),
        Variable("hx_gap", d["start_gap_mm"], description="first-turn height (sets the match)"),
        Variable("hx_wr", d["wire_radius_mm"], description="wire radius"),
        Variable("feed_h", FEED_H_MM, description="port height"),
        Variable("gnd_r", d["ground_radius_mm"], description="ground plane radius"),
    )
    radius = f"hx_s*{r0:.4f}"
    pts: list = [(0, 0, "feed_h")]
    n = SEGMENTS_PER_TURN
    for i in range(n * turns + 1):
        t = i / n  # turns completed; the start angle 90 deg puts the first point at the origin
        a = math.radians(90.0 + 360.0 * t)
        x, y = math.cos(a), math.sin(a) - 1.0
        pts.append((f"{radius}*{x:.6f}", f"{radius}*{y:.6f}", f"hx_gap + hx_p*hx_s*{s0 * t:.4f}"))
    return Model(
        name="helix",
        variables=variables,
        shapes=(
            Circle("Ground", "XY", (0, f"-{radius}", 0), "gnd_r"),
            WirePath("Helix", tuple(pts), "hx_wr"),
            Rectangle("PortSheet", "YZ", (0, "-hx_wr", 0), ("2*hx_wr", "feed_h"), conductor=False),
        ),
        ports=(LumpedPort("P1", "PortSheet", (0, 0, 0), (0, 0, "feed_h")),),
        plan=helix_plan(f0_ghz),
        notes=d.notes,
    )
