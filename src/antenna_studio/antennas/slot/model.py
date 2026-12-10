"""HFSS-ready model of the microstrip-fed half-wave slot.

The ground plane (z = 0) carries the slot, long side along x, centred at x = -feed_x, y = 0.
The feed on top (z = sub_h) runs along y from the port at y = -feed_len: 50 ohm, then the last
``t_len`` before the slot centre line as a quarter-wave transformer (``t_w`` wide; a plain 50 ohm
line until the tuner needs it). That line crosses the slot ``feed_x`` from its centre and
continues ``stub_len`` past the slot centre line as an open stub.
The board is ``board_m`` wider than the slot plus twice the offset, so it grows with both.
"""

from __future__ import annotations

from antenna_studio.antennas._common import resonant_plan, substrate_material
from antenna_studio.antennas.patch.model import edge_port
from antenna_studio.core.geometry import Box, Model, Polygon, Rectangle, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

SUB_X = "(slot_L + 2*feed_x + board_m)"
OVERLAP = "ovl"  # a joining strip reaches into the next piece, so the pieces unite


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    variables = (
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("ovl", 0.1, description="overlap of joined strips, so they unite"),
        Variable("slot_L", d["slot_L_mm"], description="slot length (sets resonance)"),
        Variable("slot_W", d["slot_W_mm"], description="slot width"),
        Variable("feed_x", d["feed_offset_mm"], description="feed offset from the slot centre (sets the resistance)"),
        Variable("stub_len", d["stub_len_mm"], description="open stub past the slot centre line (sets the reactance)"),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm microstrip width"),
        Variable("t_w", d["xfmr_width_mm"], description="transformer and stub width"),
        Variable("t_len", d["xfmr_len_mm"], description="quarter-wave transformer length"),
        Variable("feed_len", d["feed_len_mm"], description="port to slot centre line"),
        Variable("sub_top", d["sub_top_mm"], description="board beyond the slot centre line"),
        Variable("board_m", d["sub_W_mm"] - d["slot_L_mm"] - 2 * d["feed_offset_mm"], description="board margin"),
    )
    x0, y0, w, h = f"-{SUB_X}/2", "-feed_len", SUB_X, "feed_len + sub_top"
    ground = (
        (x0, y0, 0),
        (f"{SUB_X}/2", y0, 0),
        (f"{SUB_X}/2", "sub_top", 0),
        (x0, "sub_top", 0),
    )
    slot = (
        ("-feed_x - slot_L/2", "-slot_W/2", 0),
        ("-feed_x + slot_L/2", "-slot_W/2", 0),
        ("-feed_x + slot_L/2", "slot_W/2", 0),
        ("-feed_x - slot_L/2", "slot_W/2", 0),
    )
    metal = (
        Rectangle("Feed", "XY", ("-feed_w/2", "-feed_len", "sub_h"), ("feed_w", f"feed_len - t_len + {OVERLAP}")),
        Rectangle("FeedT", "XY", ("-t_w/2", "-t_len", "sub_h"), ("t_w", "t_len + stub_len")),
    )
    port_sheet, port = edge_port()
    return Model(
        name="slot",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (x0, y0, 0), (w, h, "sub_h"), mat.name),
            Polygon("Ground", ground, holes=(slot,)),
            *metal,
            port_sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
        merge=(tuple(m.name for m in metal),),
    )
