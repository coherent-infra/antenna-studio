"""HFSS-ready Yagi-Uda models.

Elements lie along Z (wire) or Y (printed) and are spaced along the boom: the reflector at
``-sp_r``, the driven dipole at 0, directors at ``i * sp_d``. Element lengths are fixed
fractions of the driven length (reflector 1.07, directors 0.957 shrinking by 0.011 each), so
tuning ``drv_L`` scales the whole array and keeps the design ratios. ``sp_r`` (reflector
spacing) moves the input impedance and is stepped to improve the match.
"""

from __future__ import annotations

from antenna_studio.antennas._common import WIRE_SEGMENTS, resonant_plan, substrate_material
from antenna_studio.antennas.dipole.model import strip_gap_port, wire_gap_port
from antenna_studio.core.geometry import Box, Cylinder, Model, Rectangle, Shape, Variable
from antenna_studio.core.models import SubstrateSpec, SynthesisResult

REFLECTOR_RATIO = 1.07


def director_ratio(i: int) -> float:
    """Length of director ``i`` (1-based) as a fraction of the driven element."""
    return 0.957 - 0.011 * (i - 1)


def _n(d: SynthesisResult) -> int:
    return round(d["directors"])


def wire_model(f0_ghz: float, d: SynthesisResult) -> Model:
    sheet, port = wire_gap_port("-gap/2")
    shapes: list[Shape] = [
        Cylinder("Driven_top", "Z", (0, 0, "gap/2"), "wire_r", "(drv_L - gap)/2", "pec", WIRE_SEGMENTS),
        Cylinder("Driven_bottom", "Z", (0, 0, "-gap/2"), "wire_r", "-(drv_L - gap)/2", "pec", WIRE_SEGMENTS),
        Cylinder(
            "Reflector",
            "Z",
            (0, "-sp_r", f"-{REFLECTOR_RATIO}*drv_L/2"),
            "wire_r",
            f"{REFLECTOR_RATIO}*drv_L",
            "pec",
            WIRE_SEGMENTS,
        ),
    ]
    for i in range(1, _n(d) + 1):
        r = director_ratio(i)
        shapes.append(
            Cylinder(
                f"Director{i}",
                "Z",
                (0, f"{i}*sp_d", f"-{r:.4f}*drv_L/2"),
                "wire_r",
                f"{r:.4f}*drv_L",
                "pec",
                WIRE_SEGMENTS,
            )
        )
    shapes.append(sheet)
    return Model(
        name="yagi",
        variables=(
            Variable("wire_r", d["wire_radius_mm"], description="wire radius"),
            Variable("gap", d["feed_gap_mm"], description="feed gap"),
            Variable("drv_L", d["driven_len_mm"], description="driven element length (sets resonance)"),
            Variable("sp_r", d["reflector_dist_mm"], description="reflector spacing (sets the match)"),
            Variable("sp_d", d["director_dist_mm"], description="director spacing"),
        ),
        shapes=tuple(shapes),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )


def printed_model(f0_ghz: float, sub: SubstrateSpec, d: SynthesisResult) -> Model:
    mat = substrate_material(sub)
    n = _n(d)
    sheet, port = strip_gap_port()
    arm = "(drv_L - gap)/2"
    refl = f"{REFLECTOR_RATIO}*drv_L"
    shapes: list[Shape] = [
        Box(
            "Substrate",
            ("-(sp_r + margin)", f"-({refl})/2 - margin", 0),
            (f"sp_r + {n}*sp_d + 2*margin", f"{refl} + 2*margin", "sub_h"),
            mat.name,
        ),
        Rectangle("Driven_pos", "XY", ("-strip_w/2", "gap/2", "sub_h"), ("strip_w", arm)),
        Rectangle("Driven_neg", "XY", ("-strip_w/2", f"-gap/2 - {arm}", "sub_h"), ("strip_w", arm)),
        Rectangle("Reflector", "XY", ("-sp_r - strip_w/2", f"-({refl})/2", "sub_h"), ("strip_w", refl)),
    ]
    for i in range(1, n + 1):
        length = f"{director_ratio(i):.4f}*drv_L"
        shapes.append(
            Rectangle(f"Director{i}", "XY", (f"{i}*sp_d - strip_w/2", f"-({length})/2", "sub_h"), ("strip_w", length))
        )
    shapes.append(sheet)
    return Model(
        name="printed_yagi",
        variables=(
            Variable("sub_h", sub.h_mm, description="substrate thickness"),
            Variable("strip_w", d["strip_width_mm"], description="strip width"),
            Variable("gap", d["feed_gap_mm"], description="feed gap"),
            Variable("drv_L", d["driven_len_mm"], description="driven element length (sets resonance)"),
            Variable("sp_r", d["reflector_dist_mm"], description="reflector spacing (sets the match)"),
            Variable("sp_d", d["director_dist_mm"], description="director spacing"),
            Variable("margin", d["margin_mm"], description="substrate beyond the elements"),
        ),
        materials=(mat,),
        shapes=tuple(shapes),
        ports=(port,),
        plan=resonant_plan(f0_ghz),
        notes=d.notes,
    )
