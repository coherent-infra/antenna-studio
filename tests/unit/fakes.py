"""Test doubles for PyAEDT: a fake HFSS application that records calls, and fake solution data."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np

from antenna_studio.core.antenna import AntennaDefinition, Family, SubstrateUse


class FakeData:
    def __init__(self, f: np.ndarray, unit: str, s11: np.ndarray, z: np.ndarray, port: str = "P1") -> None:
        self.primary_sweep = "Freq"
        self.units_sweeps = {"Freq": unit}
        self._d = {
            f"dB(S({port},{port}))": s11,
            f"re(Z({port},{port}))": z.real,
            f"im(Z({port},{port}))": z.imag,
        }
        self._f = f

    def get_expression_data(self, expression: str) -> tuple[np.ndarray, np.ndarray]:
        return self._f, self._d[expression]


class FakeHfss:
    """Records calls; ``fail`` names a method that should report failure."""

    def __init__(self, fail: str = "", data: list[Any] | None = None) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.vars: dict[str, str] = {}
        self.fail = fail
        self.data = list(data or [])
        self.materials = SimpleNamespace(add_material=self._add_material)
        self.modeler = SimpleNamespace(
            model_units="",
            create_box=self._rec("create_box"),
            create_cylinder=self._rec("create_cylinder"),
            create_polyline=self._rec("create_polyline"),
            create_rectangle=self._rec("create_rectangle"),
            create_circle=self._rec("create_circle"),
            subtract=self._rec("subtract"),
            unite=self._rec("unite"),
            create_air_region=self._rec("create_air_region", SimpleNamespace(name="Region")),
        )
        self.post = SimpleNamespace(get_solution_data=self._solution, create_report=self._rec("create_report"))
        self._create_boundary = self._rec("_create_boundary")  # lumped RLC elements

    def _rec(self, name: str, ret: Any = True) -> Any:
        def f(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, args, kwargs))
            return False if self.fail == name else ret

        return f

    def _add_material(self, name: str) -> Any:
        self.calls.append(("add_material", (name,), {}))
        return SimpleNamespace(
            name=name,
            permittivity=None,
            dielectric_loss_tangent=None,
            conductivity=None,
            set_djordjevic_sarkar_model=self._rec("set_djordjevic_sarkar_model"),
        )

    def _solution(self, **kwargs: Any) -> Any:
        self.calls.append(("get_solution_data", (), kwargs))
        return self.data.pop(0) if self.data else None

    def __setitem__(self, k: str, v: str) -> None:
        self.vars[k] = v

    def __getattr__(self, name: str) -> Any:  # every other HFSS method
        if name.startswith("_"):
            raise AttributeError(name)
        return self._rec(name)

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


class SketchAntenna(AntennaDefinition):
    """A plug-in style antenna with synthesis but no solver model (nothing built in lacks one)."""

    key = "sketch"
    label = "Sketch"
    family = Family.WIRE
    substrate_use = SubstrateUse.NONE
    summary = "test antenna: synthesis only"

    def _synthesize(self, f0_ghz: float, sub: Any, params: Any, notes: list[str]) -> dict[str, float]:
        return {"length_mm": 150.0 / f0_ghz}
