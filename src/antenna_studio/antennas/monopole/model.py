"""HFSS-ready monopole models.

Wire: a PEC cylinder along +Z above a disc ground plane of radius ``gnd_r``, fed across a gap at
the ground. Printed: a wide strip on a microstrip feed, over a partial ground plane on the back;
the ground stops ``gnd_gap`` short of the strip. ``mono_L`` sets the resonance; on the printed
version ``gnd_gap`` sets the match (it has no closed form, so it is stepped).
"""

from __future__ import annotations

from antenna_studio.antennas._common import WIRE_SEGMENTS, resonant_plan, substrate_material
from antenna_studio.antennas.dipole.model import wire_gap_port
from antenna_studio.core.geometry import Box, Circle, Cylinder, LumpedPort, Model, Polygon, Rectangle, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult


def wire_model(f0_ghz: float, d: SynthesisResult) -> Model:
    sheet, port = wire_gap_port("0")
    return Model(
        name="monopole",
        variables=(
            Variable("wire_r", d["wire_radius_mm"], description="wire radius"),
            Variable("gap", d["feed_gap_mm"], description="feed gap"),
            Variable("mono_L", d["monopole_len_mm"], description="height above the gap (sets resonance)"),
            Variable("gnd_r", d["ground_radius_mm"], description="ground plane radius"),
        ),
        shapes=(
            Circle("Ground", "XY", (0, 0, 0), "gnd_r"),
            Cylinder("Monopole", "Z", (0, 0, "gap"), "wire_r", "mono_L", "pec", WIRE_SEGMENTS),
            sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )


def printed_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    return Model(
        name="printed_monopole",
        variables=(
            Variable("sub_h", sub.h_mm, description="substrate thickness"),
            Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
            Variable("feed_len", d["feed_len_mm"], description="feed line length"),
            Variable("mono_w", d["monopole_width_mm"], description="monopole strip width"),
            Variable("mono_L", d["monopole_len_mm"], description="monopole length (sets resonance)"),
            Variable("gnd_gap", d["ground_gap_mm"], description="ground-to-strip gap (sets the match)"),
            Variable("margin", d["margin_mm"], description="substrate beyond the strip"),
            Variable("sub_W", d["sub_W_mm"], description="substrate width"),
        ),
        materials=(mat,),
        shapes=(
            Box("Substrate", ("-sub_W/2", "-feed_len", 0), ("sub_W", "feed_len + mono_L + margin", "sub_h"), mat.name),
            Rectangle("Ground", "XY", ("-sub_W/2", "-feed_len", 0), ("sub_W", "feed_len - gnd_gap")),
            Polygon(
                "Monopole",
                (
                    ("-feed_w/2", "-feed_len", "sub_h"),
                    ("feed_w/2", "-feed_len", "sub_h"),
                    ("feed_w/2", 0, "sub_h"),
                    ("mono_w/2", 0, "sub_h"),
                    ("mono_w/2", "mono_L", "sub_h"),
                    ("-mono_w/2", "mono_L", "sub_h"),
                    ("-mono_w/2", 0, "sub_h"),
                    ("-feed_w/2", 0, "sub_h"),
                ),
            ),
            Polygon(
                "PortSheet",
                (
                    ("-feed_w/2", "-feed_len", 0),
                    ("feed_w/2", "-feed_len", 0),
                    ("feed_w/2", "-feed_len", "sub_h"),
                    ("-feed_w/2", "-feed_len", "sub_h"),
                ),
                conductor=False,
            ),
        ),
        ports=(LumpedPort("P1", "PortSheet", (0, "-feed_len", 0), (0, "-feed_len", "sub_h")),),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
