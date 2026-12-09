"""Parse quantities typed by people: ``2.45GHz``, ``2450 MHz``, ``1.6mm``, ``62 mil``, or bare numbers."""

from __future__ import annotations

import re

_FREQ_TO_GHZ = {"hz": 1e-9, "khz": 1e-6, "mhz": 1e-3, "ghz": 1.0, "thz": 1e3}
_LEN_TO_MM = {"um": 1e-3, "mm": 1.0, "cm": 10.0, "m": 1000.0, "mil": 0.0254, "in": 25.4}

_QTY = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([A-Za-zµ]*)\s*$")


def _split(value: str | float | int) -> tuple[float, str]:
    if isinstance(value, bool):
        raise ValueError("expected a number, got a boolean")
    if isinstance(value, (int, float)):
        return float(value), ""
    m = _QTY.match(value)
    if not m:
        raise ValueError(f"cannot read the quantity {value!r}")
    return float(m.group(1)), m.group(2).lower().replace("µ", "u")


def to_ghz(value: str | float | int) -> float:
    """Frequency in GHz. Bare numbers are taken as GHz."""
    number, unit = _split(value)
    if not unit:
        return number
    if unit not in _FREQ_TO_GHZ:
        raise ValueError(f"unknown frequency unit {unit!r} in {value!r} (use Hz, kHz, MHz, GHz)")
    return number * _FREQ_TO_GHZ[unit]


def to_mm(value: str | float | int) -> float:
    """Length in mm. Bare numbers are taken as mm."""
    number, unit = _split(value)
    if not unit:
        return number
    if unit not in _LEN_TO_MM:
        raise ValueError(f"unknown length unit {unit!r} in {value!r} (use um, mm, cm, m, mil, in)")
    return number * _LEN_TO_MM[unit]
