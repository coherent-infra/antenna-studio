"""HFSS-ready model of the band-notched UWB half-disc monopole (BSFA).

The board runs along x from the disc's flat edge (x = -Rd) to the port (x = Lf). On top
(z = sub_h): a 50 ohm feed line from the port to the disc, the half disc (centre disc_off (1 mm) short of the
line's end, its round edge towards the feed, drawn as ``ARC_SEGMENTS`` straight pieces), and two
open stubs ``Ls`` long on opposite sides of the line, ``d`` apart around x = xc: together they
cut the notch at f0. Below (z = 0): a partial ground plane from 1.5 mm past the disc to the port,
with a short notch under the start of the feed line. The lumped port sits across the board at
the feed end, x = Lf.
"""

from __future__ import annotations

import math

from antenna_studio.antennas._common import substrate_material
from antenna_studio.core.geometry import Box, LumpedPort, Model, Point, Polygon, Rectangle, SolvePlan, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

ARC_SEGMENTS = 32
OVERLAP = "ovl"  # a joining strip reaches into the next piece, so the pieces unite


def half_disc_points(r_mm: float) -> tuple[Point, ...]:
    """The disc of radius Rd centred at x = 1 - Rd, cut at x = -Rd (the round side faces +x)."""
    t_max = math.acos(-1.0 / r_mm)  # where the circle meets the cut line x = -Rd
    pts: list[Point] = []
    for i in range(ARC_SEGMENTS + 1):
        t = -t_max + 2 * t_max * i / ARC_SEGMENTS
        pts.append((f"disc_off - Rd + Rd*{math.cos(t):.6f}", f"Rd*{math.sin(t):.6f}", "sub_h"))
    return tuple(pts)


def notch_plan(f0_ghz: float, f_start_ghz: float) -> SolvePlan:
    """Mesh at the notch; sweep from the band start (or 0.7 f0) to 1.5 f0."""
    return SolvePlan(
        f_adapt_ghz=f0_ghz,
        sweep_start_ghz=min(f_start_ghz, 0.7 * f0_ghz),
        sweep_stop_ghz=1.5 * f0_ghz,
        sweep_points=241,
    )


def build_model(f0_ghz: float, f_start_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("ovl", 0.1, description="overlap of joined strips, so they unite"),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm feed width"),
        Variable("Rd", d["disc_radius_mm"], description="half-disc radius (sets the band start)"),
        Variable("Lf", d["feed_len_mm"], description="feed line length"),
        Variable("Ls", d["stub_len_mm"], description="stub length (sets the notch)"),
        Variable("d", d["stub_spacing_mm"], description="stub spacing"),
        Variable("Wst", d["stub_width_mm"], description="stub width"),
        Variable("xc", d["stub_centre_mm"], description="stub pair centre"),
        Variable("gnd_gap", d["ground_edge_mm"], description="disc-to-ground gap"),
        Variable("gnd_notch", 2.5, description="length of the ground notch under the feed"),
        Variable("edge_pad", 0.5, description="board margin beside the disc"),
        Variable("disc_off", 1.0, description="disc overlap past the feed line start"),
    )
    yw = "(Rd + edge_pad)"
    ground = (
        ("gnd_gap", f"-{yw}", 0),
        ("Lf", f"-{yw}", 0),
        ("Lf", yw, 0),
        ("gnd_gap", yw, 0),
        ("gnd_gap", "feed_w/2", 0),
        ("gnd_gap + gnd_notch", "feed_w/2", 0),
        ("gnd_gap + gnd_notch", "-feed_w/2", 0),
        ("gnd_gap", "-feed_w/2", 0),
    )
    metal = (
        Rectangle("Feed", "XY", (0, "-feed_w/2", "sub_h"), ("Lf", "feed_w")),
        Polygon("Disc", half_disc_points(d["disc_radius_mm"])),
        Rectangle("Stub1", "XY", ("xc - d/2 - Wst/2", f"feed_w/2 - {OVERLAP}", "sub_h"), ("Wst", f"Ls + {OVERLAP}")),
        Rectangle("Stub2", "XY", ("xc + d/2 - Wst/2", "-feed_w/2 - Ls", "sub_h"), ("Wst", f"Ls + {OVERLAP}")),
    )
    port_sheet = Rectangle("PortSheet", "YZ", ("Lf", "-feed_w/2", 0), ("feed_w", "sub_h"), conductor=False)
    port = LumpedPort("P1", "PortSheet", ("Lf", 0, 0), ("Lf", 0, "sub_h"))
    return Model(
        name="bsfa",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", ("-Rd", f"-{yw}", 0), ("Rd + Lf", f"2*{yw}", "sub_h"), mat.name),
            Polygon("Ground", ground),
            *metal,
            port_sheet,
        ),
        ports=(port,),
        plan=notch_plan(f0_ghz, f_start_ghz),
        notes=d.notes,
        merge=(tuple(m.name for m in metal),),
    )
