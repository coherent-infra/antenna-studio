"""Typed data models shared by every layer."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from antenna_studio.core.units import to_ghz, to_mm
from antenna_studio.materials import conductors, substrates
from antenna_studio.materials.dispersion import djordjevic_sarkar


class SubstrateSpec(BaseModel):
    """A dielectric slab: material and thickness."""

    model_config = ConfigDict(frozen=True)

    name: str = "Custom"
    er: float = Field(gt=1.0, description="relative permittivity")
    tand: float = Field(ge=0.0, description="loss tangent")
    h_mm: float = Field(gt=0.0, description="thickness (mm)")
    f_spec_ghz: float | None = Field(
        default=None, gt=0.0, description="frequency where er and tand are quoted (GHz); None: the design frequency"
    )

    @field_validator("h_mm", mode="before")
    @classmethod
    def _h(cls, v: Any) -> float:
        return to_mm(v)

    def at(self, f_ghz: float) -> SubstrateSpec:
        """This board's er and tand at ``f_ghz`` (Djordjevic-Sarkar model), quoted at ``f_ghz``."""
        if self.f_spec_ghz is None or self.f_spec_ghz == f_ghz:
            return self
        er, tand = djordjevic_sarkar(self.er, self.tand, self.f_spec_ghz, f_ghz)
        return self.model_copy(update={"er": er, "tand": tand, "f_spec_ghz": f_ghz})


class MaterialOptions(BaseModel):
    """How real the materials are. The defaults (a perfect conductor, constant er and tand) match
    every result before these options existed."""

    model_config = ConfigDict(frozen=True)

    conductor: str = Field(
        default=conductors.PEC,
        description="pec (lossless), a metal (copper, silver, gold, aluminium, brass) or a conductivity in S/m",
    )
    dispersive: bool = Field(
        default=False, description="er and tand follow frequency (Djordjevic-Sarkar) instead of staying constant"
    )

    @field_validator("conductor", mode="before")
    @classmethod
    def _conductor(cls, v: Any) -> str:
        return conductors.normalise(v)

    @property
    def conductivity(self) -> float | None:
        """S/m; None for a perfect conductor."""
        return conductors.conductivity(self.conductor)

    @property
    def ideal(self) -> bool:
        return self.conductor == conductors.PEC and not self.dispersive


class DesignRequest(BaseModel):
    """What the user asks for: an antenna type, a frequency, a substrate (or free space) and extras."""

    model_config = ConfigDict(frozen=True)

    antenna: str
    f0_ghz: float = Field(gt=0.0, description="design frequency (GHz); its meaning depends on the antenna")
    substrate: SubstrateSpec | None = Field(default=None, description="None means free space")
    params: dict[str, float | int] = Field(default_factory=dict)
    materials: MaterialOptions = Field(default_factory=MaterialOptions)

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
        conductor: str | float | None = None,
        dispersive: bool | None = None,
        **params: float | int,
    ) -> DesignRequest:
        """Build a request from loose inputs.

        ``substrate`` is a catalogue name (``"FR4"``, ``"RO4003C"``) or ``"Custom"``; ``er`` and
        ``tand`` override catalogue values and are required for a custom board. ``None`` with no
        ``er`` means free space. Values given here are taken as quoted at the design frequency.
        ``conductor`` and ``dispersive`` set the :class:`MaterialOptions` (default: ideal materials).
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
                    f_spec_ghz=cat.f_spec_ghz if er is None and tand is None else None,
                )
        opts: dict[str, Any] = {}
        if conductor is not None:
            opts["conductor"] = conductor
        if dispersive is not None:
            opts["dispersive"] = dispersive
        return cls(
            antenna=antenna, f0_ghz=to_ghz(f0), substrate=sub, params=dict(params), materials=MaterialOptions(**opts)
        )

    @property
    def free_space(self) -> bool:
        return self.substrate is None

    @property
    def design_substrate(self) -> SubstrateSpec | None:
        """The board as synthesis sees it: with the dispersive option, its er and tand at f0."""
        if self.substrate is None or not self.materials.dispersive:
            return self.substrate
        return self.substrate.at(self.f0_ghz)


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
