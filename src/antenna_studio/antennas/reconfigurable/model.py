"""HFSS-ready model of the frequency-reconfigurable patch.

The geometry is anchored at the switch, so the port and the switch stay put while lengths change:
the main patch runs from y = -patch_L1 to 0 (inset-fed from the port at y = -feed_len), the switch
gap from 0 to sw_gap, and the extension from sw_gap to sw_gap + ext_L. The switch is a lumped
R || C sheet across the gap over the full patch width (many diodes in parallel): sw_R = 10 kohm is
OFF (resonance at f0), 1 ohm is ON (patch and extension together, resonance at f_on).
"""

from __future__ import annotations

from antenna_studio.antennas._common import substrate_material
from antenna_studio.constants import INSET_GAP_MM
from antenna_studio.core.geometry import (
    Box,
    LumpedPort,
    LumpedRLC,
    Model,
    Polygon,
    Rectangle,
    SolvePlan,
    Variable,
)
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

R_OFF_OHM = 1.0e4
R_ON_OHM = 1.0
C_SWITCH_PF = 0.2


def switch_plan(f_off_ghz: float, f_on_ghz: float) -> SolvePlan:
    """Mesh at the OFF resonance; sweep wide enough for both states."""
    return SolvePlan(
        f_adapt_ghz=f_off_ghz, sweep_start_ghz=0.8 * f_on_ghz, sweep_stop_ghz=1.2 * f_off_ghz, sweep_points=161
    )


def build_model(f_off_ghz: float, f_on_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    l1 = d["patch_L1_mm"]
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("patch_W", d["patch_W_mm"], description="patch width"),
        Variable("patch_L1", l1, description="main patch length (sets the OFF resonance)"),
        Variable("inset_y", max(d["inset_depth_mm"], 0.02 * l1), description="inset depth (sets the match)"),
        Variable("ext_L", d["ext_L_mm"], description="extension length (sets the ON resonance)"),
        Variable("ext_max", d["ext_L_max_mm"], description="longest extension the board leaves room for"),
        Variable("sw_gap", d["sw_gap_mm"], description="switch gap"),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
        Variable("feed_len", d["feed_len_mm"], description="port to switch distance"),
        Variable("gap", INSET_GAP_MM, description="inset notch width"),
        Variable("sw_R", R_OFF_OHM, unit="ohm", description="switch resistance (10 kohm OFF, 1 ohm ON)"),
        Variable("sw_C", C_SWITCH_PF, unit="pF", description="switch capacitance"),
    )
    sub_w, sub_len = "patch_W + 6*sub_h", "feed_len + sw_gap + ext_max + 3*sub_h"
    y_in = "-patch_L1 + inset_y"
    patch = Polygon(
        "Patch",
        (
            ("-feed_w/2", "-feed_len", "sub_h"),
            ("feed_w/2", "-feed_len", "sub_h"),
            ("feed_w/2", y_in, "sub_h"),
            ("feed_w/2 + gap", y_in, "sub_h"),
            ("feed_w/2 + gap", "-patch_L1", "sub_h"),
            ("patch_W/2", "-patch_L1", "sub_h"),
            ("patch_W/2", 0, "sub_h"),
            ("-patch_W/2", 0, "sub_h"),
            ("-patch_W/2", "-patch_L1", "sub_h"),
            ("-feed_w/2 - gap", "-patch_L1", "sub_h"),
            ("-feed_w/2 - gap", y_in, "sub_h"),
            ("-feed_w/2", y_in, "sub_h"),
        ),
    )
    port_sheet = Polygon(
        "PortSheet",
        (
            ("-feed_w/2", "-feed_len", 0),
            ("feed_w/2", "-feed_len", 0),
            ("feed_w/2", "-feed_len", "sub_h"),
            ("-feed_w/2", "-feed_len", "sub_h"),
        ),
        conductor=False,
    )
    return Model(
        name="reconfigurable",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", ("-(patch_W + 6*sub_h)/2", "-feed_len", 0), (sub_w, sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", ("-(patch_W + 6*sub_h)/2", "-feed_len", 0), (sub_w, sub_len)),
            patch,
            Rectangle("Extension", "XY", ("-patch_W/2", "sw_gap", "sub_h"), ("patch_W", "ext_L")),
            Rectangle("SwitchSheet", "XY", ("-patch_W/2", 0, "sub_h"), ("patch_W", "sw_gap"), conductor=False),
            port_sheet,
        ),
        ports=(LumpedPort("P1", "PortSheet", (0, "-feed_len", 0), (0, "-feed_len", "sub_h")),),
        rlcs=(LumpedRLC("Switch", "SwitchSheet", (0, 0, "sub_h"), (0, "sw_gap", "sub_h"), "sw_R", "sw_C"),),
        plan=switch_plan(f_off_ghz, f_on_ghz),
        notes=d.notes,
    )
