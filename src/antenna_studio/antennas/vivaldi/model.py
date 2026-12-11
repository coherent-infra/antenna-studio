"""HFSS-ready model of the antipodal Vivaldi.

Two exponentially flared arms on opposite faces of the board, opening along +x. The top arm
(z = sub_h) starts as the 50 ohm strip, the bottom arm (z = 0) as a wider ground strip; after a
straight feed section ``xs`` each flares over the taper length to the half aperture. The inner
(slot) edge crosses over to the far side, reaching ``rin`` A along (exp(rn u) - 1) / (exp(rn) - 1),
u = 0..1. The outer edge climbs to +A (top) / -A (bottom) along a quarter ellipse over the first
``OUTER_RISE`` of the taper and then runs straight, so each arm is a broad lobe: in HFSS that
matched FR4 from the cutoff up, where an exponential outer edge (a thin curved arm) left the
whole band near -5 dB. Edges are drawn as ``SEGMENTS`` straight pieces.

Tuning variables (dimensionless): ``viv_s`` scales the whole flare (sets the lower cutoff),
``rn`` the opening rate, ``vk`` the taper length, ``rin`` the inner/outer aperture ratio.
The lumped port sits across the board at x = 0, from the bottom strip to the top strip.
"""

from __future__ import annotations

import math

from antenna_studio.antennas._common import substrate_material
from antenna_studio.core.geometry import Box, LumpedPort, Model, Point, Polygon, Rectangle, SolvePlan, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

SEGMENTS = 24
BAND_FACTOR = 3.0  # the band is f0 to 3 f0
OUTER_RISE = 0.3  # the outer edge reaches the full aperture over this fraction of the taper
VL = "(viv_s*vk*taper0)"
VA = "(viv_s*ap0)"


def _shape(u: float) -> str:
    return f"((exp(rn*{u:.5f}) - 1)/(exp(rn) - 1))"


def _outer(u: float) -> str:
    """Outer-edge rise, 0..1: a quarter ellipse over the first OUTER_RISE of the taper, then flat."""
    t = min(u / OUTER_RISE, 1.0)
    return f"{math.sqrt(1 - (1 - t) ** 2):.5f}"


def _x(u: float) -> str:
    return f"xs + {u:.5f}*{VL}"


def arm_points(top: bool) -> tuple[Point, ...]:
    us = [i / SEGMENTS for i in range(SEGMENTS + 1)]
    z = "sub_h" if top else 0
    w = "feed_w/2" if top else "gnd_w/2"
    sign = "" if top else "-"
    start: list[Point] = [(0, f"{sign}(-{w})", z), (0, f"{sign}({w})", z)]
    outer: list[Point] = [(_x(u), f"{sign}({w} + ({VA} - {w})*{_outer(u)})", z) for u in us]
    inner: list[Point] = [(_x(u), f"{sign}(-{w} + (rin*{VA} + {w})*{_shape(u)})", z) for u in reversed(us)]
    return tuple(start + outer + inner)


def wideband_plan(f0_ghz: float) -> SolvePlan:
    """Mesh adapted at the top of the band; sweep a little past both band edges."""
    top = BAND_FACTOR * f0_ghz
    return SolvePlan(f_adapt_ghz=2 * f0_ghz, sweep_start_ghz=0.7 * f0_ghz, sweep_stop_ghz=1.1 * top, sweep_points=201)


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("viv_s", 1.0, unit="", description="size scale (sets the lower cutoff)"),
        Variable("rn", d["rate_rn"], unit="", description="exponential opening rate"),
        Variable("vk", 1.0, unit="", description="taper length factor"),
        Variable("rin", d["inner_half_ap_mm"] / d["half_aperture_mm"], unit="", description="inner / outer aperture"),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm strip width"),
        Variable("gnd_w", d["gnd_strip_mm"], description="ground strip width"),
        Variable("xs", d["feed_len_mm"], description="straight feed section"),
        Variable("taper0", d["taper_len_mm"], description="synthesized taper length"),
        Variable("ap0", d["half_aperture_mm"], description="synthesized half aperture"),
        Variable("margin", 2.0, description="board edge beyond the aperture"),
    )
    half = f"({VA} + margin)"
    port_sheet = Rectangle("PortSheet", "YZ", (0, "-feed_w/2", 0), ("feed_w", "sub_h"), conductor=False)
    port = LumpedPort("P1", "PortSheet", (0, 0, 0), (0, 0, "sub_h"))
    return Model(
        name="vivaldi",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (0, f"-{half}", 0), (f"xs + {VL}", f"2*{half}", "sub_h"), mat.name),
            Polygon("ArmTop", arm_points(top=True)),
            Polygon("ArmBottom", arm_points(top=False)),
            port_sheet,
        ),
        ports=(port,),
        plan=wideband_plan(f0_ghz),
        notes=d.notes,
    )
