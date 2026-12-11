"""HFSS-ready model of the axial-mode helix over a round ground plane, with a matching strip.

The helix turns around the axis x = 0, y = -radius (counter-clockwise rising along +z, so RHCP
towards +z), starting at the feed point, the origin. Its first quarter turn is a flat strip
``mt_w`` wide at height ``feed_h`` above the ground: a quarter-wave transformer from the helix's
~140 ohm to the 50 ohm port (see the synthesis). The port joins the ground to the strip's start;
the wire helix of radius ``hx_s*R0`` and pitch ``hx_p*hx_s*S0`` rises from the strip's end.
``hx_s`` is a length (1 mm = as synthesized) so every coordinate stays a length.
"""

from __future__ import annotations

import math

from antenna_studio.core.geometry import (
    Circle,
    LumpedPort,
    Model,
    Polygon,
    Rectangle,
    SolvePlan,
    Variable,
    WirePath,
)
from antenna_studio.core.models import SynthesisResult

SEGMENTS_PER_TURN = 16
STRIP_TURNS = 0.25  # the matching strip is the first quarter turn
STRIP_SEGMENTS = 8


def helix_plan(f0_ghz: float) -> SolvePlan:
    """Mesh at f0; a sweep that keeps fields, for the boresight axial ratio over frequency."""
    return SolvePlan(
        f_adapt_ghz=f0_ghz, sweep_start_ghz=0.75 * f0_ghz, sweep_stop_ghz=1.25 * f0_ghz, sweep_points=101,
        sweep_fields=True,
    )  # fmt: skip


def _xy(t: float) -> tuple[float, float]:
    """Unit-radius position after ``t`` turns; the start angle 90 deg puts t = 0 at the origin."""
    a = math.radians(90.0 + 360.0 * t)
    return math.cos(a), math.sin(a) - 1.0


def build_model(f0_ghz: float, d: SynthesisResult, turns: int) -> Model:
    r0, s0 = d["radius_mm"], d["pitch_mm"]
    variables = (
        Variable("hx_s", 1.0, description="size scale (1 = as synthesized; sets the frequency)"),
        Variable("hx_p", 1.0, unit="", description="pitch factor (sets the axial ratio)"),
        Variable("mt_w", d["match_width_mm"], description="matching strip width (sets the match)"),
        Variable("feed_h", d["match_height_mm"], description="matching strip height above the ground"),
        Variable("hx_wr", d["wire_radius_mm"], description="wire radius"),
        Variable("gnd_r", d["ground_radius_mm"], description="ground plane radius"),
    )
    radius = f"hx_s*{r0:.4f}"

    # the strip: an annular quarter sector at z = feed_h, mt_w wide, centred on the helix radius
    ts = [STRIP_TURNS * i / STRIP_SEGMENTS for i in range(STRIP_SEGMENTS + 1)]

    def ring(t: float, offset: str) -> tuple[str, str, str]:
        a = math.radians(90.0 + 360.0 * t)
        r = f"({radius} {offset} mt_w/2)"
        return (f"{r}*{math.cos(a):.6f}", f"{r}*{math.sin(a):.6f} - {radius}", "feed_h")

    strip = tuple(ring(t, "+") for t in ts) + tuple(ring(t, "-") for t in reversed(ts))

    # the wire: from the strip's end, rising with the pitch
    pts: list = []
    n = SEGMENTS_PER_TURN
    start = round(STRIP_TURNS * n)
    for i in range(start, n * turns + 1):
        t = i / n
        x, y = _xy(t)
        rise = s0 * (t - STRIP_TURNS)
        pts.append((f"{radius}*{x:.6f}", f"{radius}*{y:.6f}", f"feed_h + hx_p*hx_s*{rise:.4f}"))
    return Model(
        name="helix",
        variables=variables,
        shapes=(
            Circle("Ground", "XY", (0, f"-{radius}", 0), "gnd_r"),
            Polygon("MatchStrip", strip),
            WirePath("Helix", tuple(pts), "hx_wr"),
            Rectangle("PortSheet", "YZ", (0, "-mt_w/2", 0), ("mt_w", "feed_h"), conductor=False),
        ),
        ports=(LumpedPort("P1", "PortSheet", (0, 0, 0), (0, 0, "feed_h")),),
        plan=helix_plan(f0_ghz),
        notes=d.notes,
    )
