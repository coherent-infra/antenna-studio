"""Pieces shared by several antenna models."""

from __future__ import annotations

from antenna_studio.core.geometry import Material, SolvePlan
from antenna_studio.core.models import SubstrateSpec


def substrate_material(sub: SubstrateSpec) -> Material:
    """A material named after its properties, so equal boards share one HFSS material."""
    name = f"sub_er{sub.er:g}_td{sub.tand:g}".replace(".", "p").replace("-", "m")
    return Material(name, sub.er, sub.tand)


def resonant_plan(f0_ghz: float, points: int = 131) -> SolvePlan:
    """Adaptive mesh at f0, fast sweep from 0.7 f0 to 1.3 f0: enough to find a resonance far off target."""
    return SolvePlan(f_adapt_ghz=f0_ghz, sweep_start_ghz=0.7 * f0_ghz, sweep_stop_ghz=1.3 * f0_ghz, sweep_points=points)


# Wire rods are drawn as 12-sided prisms. AEDT 2025 R2's mesher crashed ("mesh3d: unexpected
# internal software error") on a Yagi whose five rods were true curved surfaces, while the same
# array with faceted rods meshed and solved. Twelve sides change the effective radius by about
# 1 %, which moves resonance far less than the tuning tolerance.
WIRE_SEGMENTS = 12
