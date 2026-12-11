"""Typed data models shared by every layer."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from antenna_studio.core.units import to_ghz, to_mm
from antenna_studio.materials import substrates


class SubstrateSpec(BaseModel):
    """A dielectric slab: material and thickness."""

    model_config = ConfigDict(frozen=True)

    name: str = "Custom"
    er: float = Field(gt=1.0, description="relative permittivity")
    tand: float = Field(ge=0.0, description="loss tangent")
    h_mm: float = Field(gt=0.0, description="thickness (mm)")

    @field_validator("h_mm", mode="before")
    @classmethod
    def _h(cls, v: Any) -> float:
        return to_mm(v)


class DesignRequest(BaseModel):
    """What the user asks for: an antenna type, a frequency, a substrate (or free space) and extras."""

    model_config = ConfigDict(frozen=True)

    antenna: str
    f0_ghz: float = Field(gt=0.0, description="design frequency (GHz); its meaning depends on the antenna")
    substrate: SubstrateSpec | None = Field(default=None, description="None means free space")
    params: dict[str, float | int] = Field(default_factory=dict)

    @field_validator("f0_ghz", mode="before")
    @classmethod
    def _f0(cls, v: Any) -> float:
        return to_ghz(v)

    @classmethod
    def make(
        cls,
        antenna: str,
        f0: str | float,
        substrate: str | None = None,
        h: str | float | None = None,
        er: float | None = None,
        tand: float | None = None,
        **params: float | int,
    ) -> DesignRequest:
        """Build a request from loose inputs.

        ``substrate`` is a catalogue name (``"FR4"``, ``"RO4003C"``) or ``"Custom"``; ``er`` and
        ``tand`` override catalogue values and are required for a custom board. ``None`` with no
        ``er`` means free space.
        """
        sub: SubstrateSpec | None = None
        if substrate is not None or er is not None:
            if h is None:
                raise ValueError("a substrate needs its thickness h")
            if substrate is None or substrate.strip().lower() == "custom":
                if er is None or tand is None:
                    raise ValueError("a custom substrate needs both er and tand")
                sub = SubstrateSpec(name="Custom", er=er, tand=tand, h_mm=to_mm(h))
            else:
                cat = substrates.get(substrate)
                sub = SubstrateSpec(
                    name=cat.name,
                    er=cat.er if er is None else er,
                    tand=cat.tand if tand is None else tand,
                    h_mm=to_mm(h),
                )
        return cls(antenna=antenna, f0_ghz=to_ghz(f0), substrate=sub, params=dict(params))

    @property
    def free_space(self) -> bool:
        return self.substrate is None


@dataclass(frozen=True)
class SynthesisResult(Mapping[str, float]):
    """Starting dimensions from closed-form design equations.

    Behaves like a read-only dict (``res["patch_L_mm"]``) and also allows ``res.patch_L_mm``.
    Keys carry their unit as a suffix (``_mm``, ``_GHz``, ``_ohm``, ``_deg``, ``_dBi``).
    """

    antenna: str
    quantities: dict[str, float]
    notes: tuple[str, ...] = field(default=())

    def __getitem__(self, key: str) -> float:
        return self.quantities[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.quantities)

    def __len__(self) -> int:
        return len(self.quantities)

    def __getattr__(self, name: str) -> float:
        if name.startswith("_") or name in ("antenna", "quantities", "notes"):
            raise AttributeError(name)
        try:
            return self.quantities[name]
        except KeyError:
            raise AttributeError(f"{self.antenna} synthesis has no value {name!r}") from None


_UNITS = {"_mm": "mm", "_ohm": "Ω", "_ghz": "GHz", "_dbi": "dBi", "_db": "dB", "_deg": "°", "_pct": "%", "_pf": "pF"}


def quantity_row(key: str, value: float) -> list[str]:
    """A synthesis quantity as (name, value with its unit): ``R_edge_ohm`` -> (``R_edge``, ``306.8 Ω``)."""
    for suffix, unit in _UNITS.items():
        if key.endswith(suffix):
            return [key.removesuffix(suffix), f"{value:.4g} {unit}".replace("-", "−")]
    return [key, f"{value:.4g}".replace("-", "−")]
