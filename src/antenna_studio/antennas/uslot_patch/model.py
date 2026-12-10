"""HFSS-ready model of the probe-fed U-slot patch.

The model is drawn from the probe outwards: the probe is at the origin, so the patch length,
the slot dimensions and the feed position can all be tuned without moving the port (HFSS fixes a
port's integration line when it is created). The U's base is ``slot_yb`` above the patch's lower
edge and its arms point to +y. The probe sits on the centre line a fraction ``feed_f`` of the way
from the top of the base to the ends of the arms, so it stays inside the U whatever the arm length.

The probe is a vertical PEC strip in the XZ plane, 4 * probe_r wide (a strip of width w acts as a
round wire of radius w / 4), from a small gap above the ground to the patch. The lumped port fills
that gap, so no hole has to be cut in the substrate or the ground.
"""

from __future__ import annotations

from antenna_studio.antennas._common import substrate_material
from antenna_studio.core.geometry import Box, LumpedPort, Model, Polygon, Rectangle, SolvePlan, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

FEED = "slot_yb + slot_t + feed_f*(slot_ls - slot_t)"  # the probe, above the patch's lower edge


def _y(expr: str) -> str:
    """A y coordinate measured from the patch's lower edge, moved so the probe is at y = 0."""
    return f"-({FEED})" if expr == "0" else f"{expr} - ({FEED})"


def _x(expr: str) -> str:
    return expr


def uslot_plan(f0_ghz: float) -> SolvePlan:
    return SolvePlan(
        f_adapt_ghz=1.05 * f0_ghz, sweep_start_ghz=0.7 * f0_ghz, sweep_stop_ghz=1.3 * f0_ghz, sweep_points=181
    )


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("patch_W", d["patch_W_mm"], description="patch width"),
        Variable("patch_L", d["patch_L_mm"], description="patch length (patch-mode resonance)"),
        Variable("slot_t", d["slot_width_mm"], description="slot width"),
        Variable("slot_ws", d["slot_base_mm"], description="outer width of the U (its base)"),
        Variable("slot_ls", d["slot_arm_mm"], description="outer length of the U's arms (slot-mode resonance)"),
        Variable("slot_yb", d["slot_base_y_mm"], description="base of the U above the patch's lower edge"),
        Variable("feed_f", d["feed_frac"], unit="", description="probe position up the U, 0 = base, 1 = arm ends"),
        Variable("probe_r", d["probe_radius_mm"], description="probe radius (drawn as a strip 4x as wide)"),
        Variable("port_g", min(0.5, sub.h_mm / 5), description="port gap between the ground and the probe"),
        Variable("gnd_m", d["ground_margin_mm"], description="ground margin around the patch"),
    )
    yb, ls, t = "slot_yb", "slot_yb + slot_ls", "slot_yb + slot_t"
    a, ai = "slot_ws/2", "slot_ws/2 - slot_t"
    u_slot = (
        (_x(f"-{a}"), _y(yb), "sub_h"),
        (_x(a), _y(yb), "sub_h"),
        (_x(a), _y(ls), "sub_h"),
        (_x(ai), _y(ls), "sub_h"),
        (_x(ai), _y(t), "sub_h"),
        (_x(f"-({ai})"), _y(t), "sub_h"),
        (_x(f"-({ai})"), _y(ls), "sub_h"),
        (_x(f"-{a}"), _y(ls), "sub_h"),
    )
    lo, hi = _y("0"), _y("patch_L")
    patch = Polygon(
        "Patch",
        (
            (_x("-patch_W/2"), lo, "sub_h"),
            (_x("patch_W/2"), lo, "sub_h"),
            (_x("patch_W/2"), hi, "sub_h"),
            (_x("-patch_W/2"), hi, "sub_h"),
        ),
        holes=(u_slot,),
    )
    probe = Polygon(
        "Probe",
        (
            ("-2*probe_r", 0, "port_g"),
            ("2*probe_r", 0, "port_g"),
            ("2*probe_r", 0, "sub_h"),
            ("-2*probe_r", 0, "sub_h"),
        ),
    )
    port_sheet = Polygon(
        "PortSheet",
        (("-2*probe_r", 0, 0), ("2*probe_r", 0, 0), ("2*probe_r", 0, "port_g"), ("-2*probe_r", 0, "port_g")),
        conductor=False,
    )
    gx0, gy0 = "-(patch_W/2 + gnd_m)", f"-({FEED}) - gnd_m"
    gw, gl = "patch_W + 2*gnd_m", "patch_L + 2*gnd_m"
    return Model(
        name="uslot_patch",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (gx0, gy0, 0), (gw, gl, "sub_h"), mat.name),
            Rectangle("Ground", "XY", (gx0, gy0, 0), (gw, gl)),
            patch,
            probe,
            port_sheet,
        ),
        ports=(LumpedPort("P1", "PortSheet", (0, 0, 0), (0, 0, "port_g")),),
        plan=uslot_plan(f0_ghz),
        notes=d.notes,
    )
