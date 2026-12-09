"""HFSS-ready dipole models.

Wire: two PEC cylinders along Z with a feed gap at the origin, a lumped port across the gap.
Printed: two strips along Y on top of a substrate, an in-plane port across the gap. A balun
is not modelled: the port drives the dipole as if it were fed by a balanced line.

``dip_L`` (tip to tip, including the gap) sets the resonance. A dipole has no geometric knob
for its input resistance (about 73 ohm in free space), so its S11 depth is set by physics.
"""

from __future__ import annotations

from antenna_studio.antennas._common import WIRE_SEGMENTS, resonant_plan, substrate_material
from antenna_studio.core.geometry import Box, Cylinder, LumpedPort, Model, Rectangle, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult


def wire_gap_port(z_low: str) -> tuple[Rectangle, LumpedPort]:
    """Port sheet across a wire feed gap (YZ plane) with the integration line along +Z."""
    sheet = Rectangle("PortSheet", "YZ", (0, "-wire_r", z_low), ("2*wire_r", "gap"), conductor=False)
    port = LumpedPort("P1", "PortSheet", (0, 0, z_low), (0, 0, f"{z_low} + gap"))
    return sheet, port


def strip_gap_port(x: str = "0") -> tuple[Rectangle, LumpedPort]:
    """Port sheet across the gap between two coplanar strips along Y (XY plane at z = sub_h)."""
    sheet = Rectangle("PortSheet", "XY", (f"{x} - strip_w/2", "-gap/2", "sub_h"), ("strip_w", "gap"), conductor=False)
    port = LumpedPort("P1", "PortSheet", (x, "-gap/2", "sub_h"), (x, "gap/2", "sub_h"))
    return sheet, port


def wire_model(f0_ghz: float, d: SynthesisResult) -> Model:
    sheet, port = wire_gap_port("-gap/2")
    return Model(
        name="dipole",
        variables=(
            Variable("wire_r", d["wire_radius_mm"], description="wire radius"),
            Variable("gap", d["feed_gap_mm"], description="feed gap"),
            Variable("dip_L", d["dipole_total_mm"], description="tip-to-tip length (sets resonance)"),
        ),
        shapes=(
            Cylinder("Arm_top", "Z", (0, 0, "gap/2"), "wire_r", "(dip_L - gap)/2", "pec", WIRE_SEGMENTS),
            Cylinder("Arm_bottom", "Z", (0, 0, "-gap/2"), "wire_r", "-(dip_L - gap)/2", "pec", WIRE_SEGMENTS),
            sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )


def printed_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    sheet, port = strip_gap_port()
    arm = "(dip_L - gap)/2"
    return Model(
        name="printed_dipole",
        variables=(
            Variable("sub_h", sub.h_mm, description="substrate thickness"),
            Variable("strip_w", d["strip_width_mm"], description="strip width"),
            Variable("gap", d["feed_gap_mm"], description="feed gap"),
            Variable("dip_L", d["dipole_total_mm"], description="tip-to-tip length (sets resonance)"),
            Variable("margin", 0.05 * d["wavelength_mm"], description="substrate beyond the tips"),
            Variable("sub_X", d["sub_X_mm"], description="substrate width"),
        ),
        materials=(mat,),
        shapes=(
            Box("Substrate", ("-sub_X/2", "-(dip_L/2 + margin)", 0), ("sub_X", "dip_L + 2*margin", "sub_h"), mat.name),
            Rectangle("Arm_pos", "XY", ("-strip_w/2", "gap/2", "sub_h"), ("strip_w", arm)),
            Rectangle("Arm_neg", "XY", ("-strip_w/2", f"-gap/2 - {arm}", "sub_h"), ("strip_w", arm)),
            sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
