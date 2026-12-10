"""HFSS-ready model of the single-feed circularly polarised patch.

A square patch (side ``patch_L``) with its bottom-left and top-right corners cut at 45 degrees,
each leg ``cut_r * patch_L``: the cut corners lie on the +x+y diagonal, which splits the two
diagonal modes. It is fed at the middle of its bottom edge (y = 0) through a quarter-wave
transformer (``t_w`` x ``t_len``) and a 50 ohm lead from the port at y = -feed_len, which stays
fixed while the transformer changes.

The match target is S11 <= -10 dB at f0, the usual specification for a CP antenna alongside an
axial ratio <= 3 dB. In HFSS (1.6 mm FR4) the edge impedance at the CP point is about 51 ohm plus
some reactance, which a quarter-wave transformer alone cannot cancel: it reaches -10 to -13 dB.
A 50 ohm line before the transformer could cancel it in principle, but designing that line needs
the edge impedance de-embedded from the port, and the ideal-line model (no port reactance, no
junction steps) was too far off in HFSS: the design drifted with every solve and got worse.
"""

from __future__ import annotations

import math

from antenna_studio.antennas._common import substrate_material
from antenna_studio.antennas.patch.model import edge_port
from antenna_studio.constants import C_MM_GHZ
from antenna_studio.core.geometry import Box, Model, Point, Polygon, Rectangle, SolvePlan, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult
from antenna_studio.core.transmission_lines import eps_eff_ms, microstrip_width_mm

CUT = "(cut_r*patch_L)"
OVERLAP = "ovl"  # a joining strip reaches into the next piece, so the pieces unite
ZT_RANGE = (28.0, 120.0)  # realisable transformer impedances (ohm); the widest still clears the cut corners

LEAD_MIN_MM = 2.0


def feed_room_mm(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> float:
    """Port-to-edge length with room for the longest transformer the impedance range allows, and a lead."""
    lam = C_MM_GHZ / f0_ghz

    def quarter(z: float) -> float:
        w = microstrip_width_mm(sub.er, sub.h_mm, z)
        return lam / math.sqrt(eps_eff_ms(w / sub.h_mm, sub.er)) / 4

    return max(d["feed_len_mm"], max(quarter(z) for z in ZT_RANGE) + LEAD_MIN_MM + 1.0)


def cp_plan(f0_ghz: float) -> SolvePlan:
    """Fields are kept at every sweep point (the axial ratio over frequency), so the sweep is kept
    to +/-15 % around f0 with 61 points: each point with fields costs solve time."""
    return SolvePlan(
        f_adapt_ghz=f0_ghz,
        sweep_start_ghz=0.85 * f0_ghz,
        sweep_stop_ghz=1.15 * f0_ghz,
        sweep_points=61,
        sweep_fields=True,
    )


def cp_patch_points() -> tuple[Point, ...]:
    return (
        (f"-patch_L/2 + {CUT}", 0, "sub_h"),
        ("patch_L/2", 0, "sub_h"),
        ("patch_L/2", f"patch_L - {CUT}", "sub_h"),
        (f"patch_L/2 - {CUT}", "patch_L", "sub_h"),
        ("-patch_L/2", "patch_L", "sub_h"),
        ("-patch_L/2", CUT, "sub_h"),
    )


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("ovl", 0.1, description="overlap of joined strips, so they unite"),
        Variable("patch_L", d["patch_L_mm"], description="patch side (sets the CP frequency)"),
        Variable("cut_r", d["cut_ratio"], unit="", description="corner leg / patch side (sets the axial ratio)"),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
        Variable("t_w", d["xfmr_width_mm"], description="quarter-wave transformer width (sets the match)"),
        Variable("t_len", d["xfmr_len_mm"], description="quarter-wave transformer length"),
        Variable("feed_len", feed_room_mm(f0_ghz, sub, d), description="port to patch edge (fixed)"),
    )
    sub_w, sub_len = "patch_L + 6*sub_h", "feed_len + patch_L + 3*sub_h"
    port_sheet, port = edge_port()
    metal = (
        Polygon("Patch", cp_patch_points()),
        Rectangle("Xfmr", "XY", ("-t_w/2", "-t_len", "sub_h"), ("t_w", f"t_len + {OVERLAP}")),
        Rectangle("Lead", "XY", ("-feed_w/2", "-feed_len", "sub_h"), ("feed_w", f"feed_len - t_len + {OVERLAP}")),
    )
    return Model(
        name="cp_patch",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len)),
            *metal,
            port_sheet,
        ),
        ports=(port,),
        plan=cp_plan(f0_ghz),
        notes=d.notes,
        merge=(tuple(s.name for s in metal),),
    )
