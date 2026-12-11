"""Conductor catalogue: the metal that patches, ground planes, wires and walls are made of.

``pec`` (a perfect conductor, no loss) is the default. The others are the bulk DC conductivities
of the pure metals at room temperature. Plated or rough copper conducts less than pure copper;
give a number (in S/m) for that.
"""

from __future__ import annotations

PEC = "pec"

CONDUCTIVITY_S_PER_M: dict[str, float] = {
    "copper": 5.8e7,
    "silver": 6.3e7,
    "gold": 4.1e7,
    "aluminium": 3.8e7,
    "brass": 1.5e7,
}
_ALIASES = {"aluminum": "aluminium", "cu": "copper", "ag": "silver", "au": "gold", "al": "aluminium"}


def normalise(conductor: str | float) -> str:
    """``pec``, a catalogue metal, or a conductivity in S/m written as a number (``"3.5e7"``).

    Raises ValueError for anything else.
    """
    if isinstance(conductor, int | float) and not isinstance(conductor, bool):
        value = float(conductor)
    else:
        text = str(conductor).strip().lower()
        text = _ALIASES.get(text, text)
        if text == PEC or text in CONDUCTIVITY_S_PER_M:
            return text
        try:
            value = float(text)
        except ValueError:
            known = ", ".join([PEC, *CONDUCTIVITY_S_PER_M])
            raise ValueError(f"unknown conductor {conductor!r}; use {known}, or a conductivity in S/m") from None
    if not 1e5 <= value <= 1e9:
        raise ValueError(f"conductivity {value:g} S/m is not a metal's; give a value between 1e5 and 1e9 S/m")
    return f"{value:g}"


def conductivity(conductor: str) -> float | None:
    """Conductivity in S/m of a normalised conductor; None for a perfect conductor."""
    if conductor == PEC:
        return None
    return CONDUCTIVITY_S_PER_M.get(conductor) or float(conductor)


def label(conductor: str) -> str:
    """Words for reports: ``perfect conductor``, ``copper (5.8e7 S/m)``, ``3.5e7 S/m``."""
    if conductor == PEC:
        return "perfect conductor (lossless)"
    if conductor in CONDUCTIVITY_S_PER_M:
        return f"{conductor} ({CONDUCTIVITY_S_PER_M[conductor]:.3g} S/m)"
    return f"{float(conductor):.3g} S/m"
