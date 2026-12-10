"""HFSS-ready model of the 1x2 / 1x4 inset-fed patch array (see the synthesis module for the design).

Elements sit along X at ``arr_d``, their radiating edges at y = 0; each is the plain 50 ohm inset
patch. Each element's 50 ohm line starts at its feed point (y = inset_y), runs down to y = -STEM,
then across towards its pair centre, where a 70.7 ohm quarter-wave transformer (``tl``) meets the
junction. STEM = branch - (arr_d/2 - tl) - inset_y keeps the 50 ohm length from feed point to
transformer at ``branch`` (whole half-waves) whatever the inset. For two elements the 50 ohm input
line runs from that junction to the port. For four, each pair junction drops ``drop`` on a 50 ohm
line to y = -STEM - drop and runs across to a second pair of transformers at the centre.
Line lengths are measured on centrelines. The port at y = -feed_len stays fixed while tuning:
only the shared ``patch_L`` and ``inset_y`` move. All conductor pieces are united into one sheet.
"""

from __future__ import annotations

from antenna_studio.antennas._common import resonant_plan, substrate_material
from antenna_studio.antennas.patch.model import edge_port, inset_patch_points
from antenna_studio.constants import INSET_GAP_MM
from antenna_studio.core.geometry import Box, Model, Polygon, Rectangle, Shape, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

OVERLAP = "ovl"  # a joining strip reaches into the next piece, so the pieces unite
STEM = "(branch - (arr_d/2 - tl) - inset_y)"


def _tee(name: str, cx: str, y: str, half_span: str) -> list[Shape]:
    """Two 50 ohm arms from x = cx -/+ half_span in to a pair of quarter-wave transformers meeting at cx."""
    return [
        Rectangle(
            f"{name}_left",
            "XY",
            (f"({cx}) - {half_span} - feed_w/2", f"{y} - feed_w/2", "sub_h"),
            (f"{half_span} - tl + feed_w/2 + {OVERLAP}", "feed_w"),
        ),
        Rectangle(
            f"{name}_right",
            "XY",
            (f"({cx}) + tl - {OVERLAP}", f"{y} - feed_w/2", "sub_h"),
            (f"{half_span} - tl + feed_w/2 + {OVERLAP}", "feed_w"),
        ),
        Rectangle(f"{name}_xfmr", "XY", (f"({cx}) - tl", f"{y} - xf_w/2", "sub_h"), ("2*tl", "xf_w")),
    ]


def build_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    ne = int(d["elements"])
    mat = substrate_material(sub)
    variables = [
        Variable("sub_h", sub.h_mm, description="substrate thickness"),
        Variable("ovl", 0.1, description="overlap of joined strips, so they unite"),
        Variable("patch_W", d["patch_W_mm"], description="patch width"),
        Variable("patch_L", d["patch_L_mm"], description="patch length (sets resonance)"),
        Variable(
            "inset_y",
            max(d["inset_depth_mm"], 0.02 * d["patch_L_mm"]),
            description="inset depth (each element 50 ohm; sets the match)",
        ),
        Variable("feed_w", d["feed_width_mm"], description="50 ohm line width"),
        Variable("xf_w", d["xfmr_width_mm"], description="70.7 ohm transformer width"),
        Variable("tl", d["xfmr_len_mm"], description="quarter-wave transformer length"),
        Variable("arr_d", d["spacing_mm"], description="element spacing"),
        Variable("branch", d["branch_mm"], description="feed point to transformer (whole half-waves)"),
        Variable("feed_len", d["feed_len_mm"], description="port to radiating edge (fixed)"),
        Variable("gap", INSET_GAP_MM, description="inset notch width"),
        Variable("sub_X", d["sub_X_mm"], description="board width"),
    ]
    if ne == 2:
        xs, centres = ["-arr_d/2", "arr_d/2"], ["0"]
    else:
        xs, centres = ["-3*arr_d/2", "-arr_d/2", "arr_d/2", "3*arr_d/2"], ["-arr_d", "arr_d"]
        variables.append(Variable("drop", d["drop_mm"], description="pair-to-centre drop (whole half-waves)"))

    metal: list[Shape] = [Polygon(f"Elem{i}", inset_patch_points(xc, f"-{STEM}")) for i, xc in enumerate(xs, start=1)]
    for j, c in enumerate(centres, start=1):
        metal += _tee(f"Tee1_{j}", c, f"-{STEM}", "arr_d/2")
    if ne == 2:
        metal.append(
            Rectangle(
                "FeedLine", "XY", ("-feed_w/2", "-feed_len", "sub_h"), ("feed_w", f"feed_len - {STEM} + {OVERLAP}")
            )
        )
    else:
        for j, c in enumerate(centres, start=1):
            metal.append(
                Rectangle(
                    f"Drop_{j}",
                    "XY",
                    (f"({c}) - feed_w/2", f"-{STEM} - drop", "sub_h"),
                    ("feed_w", f"drop + {OVERLAP}"),
                )
            )
        metal += _tee("Tee2", "0", f"-{STEM} - drop", "arr_d")
        metal.append(
            Rectangle(
                "FeedLine",
                "XY",
                ("-feed_w/2", "-feed_len", "sub_h"),
                ("feed_w", f"feed_len - {STEM} - drop + {OVERLAP}"),
            )
        )

    sub_len = "feed_len + patch_L + 3*sub_h"
    port_sheet, port = edge_port()
    return Model(
        name="patch_array",
        variables=tuple(variables),
        materials=(mat,),
        shapes=(
            Box("Substrate", ("-sub_X/2", "-feed_len", 0), ("sub_X", sub_len, "sub_h"), mat.name),
            Rectangle("Ground", "XY", ("-sub_X/2", "-feed_len", 0), ("sub_X", sub_len)),
            *metal,
            port_sheet,
        ),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
        merge=(tuple(s.name for s in metal),),
    )
