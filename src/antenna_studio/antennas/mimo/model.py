"""HFSS-ready model of the two-port MIMO patch pair.

Two identical inset-fed patches side by side along x, centres ``mimo_d`` apart, each fed from its
own port at y = -feed_len (layout of each patch as in the single patch model). The spacing sets
the port-to-port coupling; it is not tuned, because it moves the ports.
"""

from __future__ import annotations

from antenna_studio.antennas._common import resonant_plan, substrate_material
from antenna_studio.antennas.patch.model import inset_patch_points
from antenna_studio.constants import INSET_GAP_MM
from antenna_studio.core.geometry import Box, LumpedPort, Model, Polygon, Rectangle, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

CENTRES = ("-mimo_d/2", "mimo_d/2")


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("patch_W", d["patch_W_mm"], description="patch width"),
        Variable("patch_L", d["patch_L_mm"], description="patch length (sets resonance)"),
        Variable(
            "inset_y", max(d["inset_depth_mm"], 0.02 * d["patch_L_mm"]), description="inset depth (sets the match)"
        ),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
        Variable("feed_len", d["feed_len_mm"], description="feed line length"),
        Variable("gap", INSET_GAP_MM, description="inset notch width"),
        Variable("mimo_d", d["spacing_mm"], description="centre-to-centre spacing (sets the isolation)"),
    )
    sub_w, sub_len = "mimo_d + patch_W + 6*sub_h", "feed_len + patch_L + 3*sub_h"
    patches, sheets, ports = [], [], []
    for i, xc in enumerate(CENTRES, start=1):
        patches.append(Polygon(f"Patch{i}", inset_patch_points(xc)))
        sheets.append(
            Polygon(
                f"PortSheet{i}",
                (
                    (f"({xc}) - feed_w/2", "-feed_len", 0),
                    (f"({xc}) + feed_w/2", "-feed_len", 0),
                    (f"({xc}) + feed_w/2", "-feed_len", "sub_h"),
                    (f"({xc}) - feed_w/2", "-feed_len", "sub_h"),
                ),
                conductor=False,
            )
        )
        ports.append(LumpedPort(f"P{i}", f"PortSheet{i}", (xc, "-feed_len", 0), (xc, "-feed_len", "sub_h")))
    return Model(
        name="mimo",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len)),
            *patches,
            *sheets,
        ),
        ports=tuple(ports),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
