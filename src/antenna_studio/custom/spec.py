"""The JSON specification of a custom antenna (format reference: docs/custom.md).

Lengths are in mm and frequencies in GHz. Every dimension is a named variable, so the antenna can
be tuned and edited; coordinates are expressions over those variables.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Value = float | str  # a number, or an expression over variables
Point3 = tuple[Value, Value, Value]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Targets(_Strict):
    s11_db: float = Field(default=-10.0, le=-3, ge=-40, description="S11 the match must reach (dB)")
    gain_dbi: float | None = Field(default=None, description="minimum peak gain (dBi), or none")


class MaterialSpec(_Strict):
    er: float = Field(ge=1.0, le=100.0)
    tand: float = Field(default=0.0, ge=0.0, lt=1.0)


class VariableSpec(_Strict):
    value: Value
    unit: Literal["mm", ""] = "mm"
    description: str = ""
    tune: bool = False
    freq_scaling: bool = False  # scaled with the frequency (resonant length, overall size)
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _tuned_needs_range(self) -> VariableSpec:
        if self.tune:
            if isinstance(self.value, str):
                raise ValueError("a tuned variable must have a plain number as its value, not an expression")
            if self.min is None or self.max is None or not self.min < self.value < self.max:
                raise ValueError("a tuned variable needs min < value < max")
        return self


class Repeat(_Strict):
    count: int = Field(ge=2, le=64)
    offset: Point3


class _Obj(_Strict):
    name: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$", max_length=40)
    repeat: Repeat | None = None


class BoxSpec(_Obj):
    type: Literal["box"]
    origin: Point3
    size: Point3
    material: str


class CylinderSpec(_Obj):
    type: Literal["cylinder"]
    axis: Literal["X", "Y", "Z"]
    origin: Point3  # centre of the base
    radius: Value
    height: Value
    material: str


class RectangleSpec(_Obj):
    type: Literal["rectangle"]
    plane: Literal["XY", "YZ", "ZX"]
    origin: Point3
    size: tuple[Value, Value]  # in plane order: XY dx, dy; YZ dy, dz; ZX dz, dx


class CircleSpec(_Obj):
    type: Literal["circle"]
    plane: Literal["XY", "YZ", "ZX"]
    origin: Point3  # the centre
    radius: Value


class PolylineSpec(_Obj):
    type: Literal["polyline"]
    points: list[Point3] = Field(min_length=3, max_length=120)
    closed: Literal[True] = True


ObjectSpec = Annotated[BoxSpec | CylinderSpec | RectangleSpec | CircleSpec | PolylineSpec, Field(discriminator="type")]


class SubtractSpec(_Strict):
    op: Literal["subtract"]
    blank: str
    tools: list[str] = Field(min_length=1)


class UniteSpec(_Strict):
    op: Literal["unite"]
    objects: list[str] = Field(min_length=2)


OperationSpec = Annotated[SubtractSpec | UniteSpec, Field(discriminator="op")]


class LumpedPortSpec(_Strict):
    type: Literal["lumped"]
    sheet: str
    axis: Literal["XPos", "XNeg", "YPos", "YNeg", "ZPos", "ZNeg"]  # E field, negative to positive terminal
    impedance: float = Field(default=50.0, ge=1.0, le=1000.0)


class WavePortSpec(_Strict):
    type: Literal["wave"]
    sheet: str
    line: tuple[Point3, Point3]  # the E-field integration line across the port


PortSpec = Annotated[LumpedPortSpec | WavePortSpec, Field(discriminator="type")]


class AntennaSpec(_Strict):
    name: str = Field(min_length=1, max_length=80)
    f0: float = Field(ge=0.05, le=300.0, description="design frequency (GHz)")
    band: tuple[float, float] | None = Field(default=None, description="band to match [low, high] (GHz)")
    targets: Targets = Targets()
    materials: dict[str, MaterialSpec] = {}
    variables: dict[str, VariableSpec] = Field(min_length=1)
    objects: list[ObjectSpec] = Field(min_length=1)
    operations: list[OperationSpec] = []
    pec: list[str] = []  # sheets that are conductors
    ports: list[PortSpec] = Field(min_length=1, max_length=2)
    radiation_pad_mm: float | None = Field(default=None, gt=0)
    max_solves: int = Field(default=20, ge=1, le=60)

    @model_validator(mode="after")
    def _band(self) -> AntennaSpec:
        if self.band is not None and not 0 < self.band[0] < self.band[1]:
            raise ValueError("band must be [low, high] with 0 < low < high")
        return self
