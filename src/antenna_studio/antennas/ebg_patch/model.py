"""HFSS-ready model of the inset-fed patch framed by a metasurface / EBG.

The patch is the plain inset patch. Around it, ``R`` rings of floating square cells (side
``ebg_a``, gap ``ebg_g``, ``ebg_c`` clear of the patch) sit on the same face: side columns
centred on the patch, top and bottom rows across its width (the bottom rows leave room for the
feed line). Cell positions are expressions in ``ebg_g``, so tuning the gap moves every cell.
The board is sized for the widest gap the tuner may try.
"""

from __future__ import annotations

from antenna_studio.antennas._common import resonant_plan, substrate_material
from antenna_studio.antennas.ebg_patch.synthesis import ebg_structure
from antenna_studio.antennas.patch.model import edge_port, inset_patch_points
from antenna_studio.constants import INSET_GAP_MM
from antenna_studio.core.geometry import Box, Model, Polygon, Rectangle, Shape, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

PITCH = "(ebg_a + ebg_g)"


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    st = ebg_structure(dict(d))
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
        Variable("ebg_a", d["ebg_cell_mm"], description="cell side"),
        Variable("ebg_g", d["ebg_gap_mm"], description="gap between cells (sets the gain)"),
        Variable("ebg_c", d["ebg_clearance_mm"], description="patch-to-frame clearance"),
        Variable("ebg_ext", d["ebg_extent_mm"], description="frame depth reserved on every side"),
    )
    p = PITCH
    cells: list[Shape] = []

    def add(x0: str, y0: str) -> None:
        cells.append(Rectangle(f"EBG{len(cells) + 1}", "XY", (x0, y0, "sub_h"), ("ebg_a", "ebg_a")))

    for k in range(st["R"]):
        for j in range(st["nrow"]):
            vj = j - (st["nrow"] - 1) / 2.0
            y0 = f"patch_L/2 + ({vj:+.1f})*{p} - ebg_a/2"
            add(f"patch_W/2 + ebg_c + {k}*{p}", y0)
            add(f"-patch_W/2 - ebg_c - {k}*{p} - ebg_a", y0)
        for i, ui in enumerate(st["u"]):
            x0 = f"({ui:+.1f})*{p} - ebg_a/2"
            add(x0, f"patch_L + ebg_c + {k}*{p}")
            if i in st["bottom"]:
                add(x0, f"-ebg_c - {k}*{p} - ebg_a")

    sub_w, sub_len = "patch_W + 2*ebg_ext + 6*sub_h", "feed_len + patch_L + ebg_ext + 3*sub_h"
    port_sheet, port = edge_port()
    return Model(
        name="ebg_patch",
        variables=variables,
        materials=(mat,),
        shapes=(
            Box("Substrate", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", (f"-({sub_w})/2", "-feed_len", 0), (sub_w, sub_len)),
            Polygon("Patch", inset_patch_points()),
            *cells,
            port_sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
