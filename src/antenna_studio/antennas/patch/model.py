"""HFSS-ready model of the inset-fed patch.

Layout (mm): the ground plane is at z = 0, the patch and feed at z = sub_h. The radiating edge
the feed enters is at y = 0, the patch extends to y = patch_L, and the microstrip feed runs from
the port at y = -feed_len. The inset is two notches of width ``gap`` either side of the feed,
``inset_y`` deep. All coordinates are expressions, so changing ``patch_L`` or ``inset_y`` in the
solver re-draws the patch, substrate and ground together.
"""

from __future__ import annotations

from antenna_studio.antennas._common import resonant_plan, substrate_material
from antenna_studio.constants import INSET_GAP_MM
from antenna_studio.core.geometry import (
    Box,
    LumpedPort,
    Model,
    Point,
    Polygon,
    Rectangle,
    Variable,
)
from antenna_studio.core.models import SubstrateSpec, SynthesisResult


def inset_patch_points(xc: str = "0", feed_from: str = "-feed_len", w: str = "feed_w") -> tuple[Point, ...]:
    """Outline of an inset-fed patch centred on x = ``xc``, with a feed strip ``w`` wide from y = ``feed_from``."""

    def x(off: str) -> str:
        return off if xc == "0" else f"({xc}) + {off}"

    return (
        (x(f"-{w}/2"), feed_from, "sub_h"),
        (x(f"{w}/2"), feed_from, "sub_h"),
        (x(f"{w}/2"), "inset_y", "sub_h"),
        (x(f"{w}/2 + gap"), "inset_y", "sub_h"),
        (x(f"{w}/2 + gap"), 0, "sub_h"),
        (x("patch_W/2"), 0, "sub_h"),
        (x("patch_W/2"), "patch_L", "sub_h"),
        (x("-patch_W/2"), "patch_L", "sub_h"),
        (x("-patch_W/2"), 0, "sub_h"),
        (x(f"-{w}/2 - gap"), 0, "sub_h"),
        (x(f"-{w}/2 - gap"), "inset_y", "sub_h"),
        (x(f"-{w}/2"), "inset_y", "sub_h"),
    )


def edge_port() -> tuple[Polygon, LumpedPort]:
    """Vertical port sheet across the substrate under the feed-line end (y = -feed_len), ground to strip."""
    sheet = Polygon(
        "PortSheet",
        (
            ("-feed_w/2", "-feed_len", 0),
            ("feed_w/2", "-feed_len", 0),
            ("feed_w/2", "-feed_len", "sub_h"),
            ("-feed_w/2", "-feed_len", "sub_h"),
        ),
        conductor=False,
    )
    return sheet, LumpedPort("P1", "PortSheet", (0, "-feed_len", 0), (0, "-feed_len", "sub_h"))


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult, name: str = "patch") -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("patch_W", d["patch_W_mm"], description="patch width"),
        Variable("patch_L", d["patch_L_mm"], description="patch length (sets resonance)"),
        # a zero inset (edge resistance already below 50 ohm) would leave a degenerate polygon
        Variable(
            "inset_y", max(d["inset_depth_mm"], 0.02 * d["patch_L_mm"]), description="inset depth (sets the match)"
        ),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
        Variable("feed_len", d["feed_len_mm"], description="feed line length"),
        Variable("gap", INSET_GAP_MM, description="inset notch width"),
    )
    sub_w, sub_len = "patch_W + 6*sub_h", "feed_len + patch_L + 3*sub_h"
    patch = Polygon("Patch", inset_patch_points())
    port_sheet, port = edge_port()
    return Model(
        name=name,
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len)),
            patch,
            port_sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
