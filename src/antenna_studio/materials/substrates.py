"""Substrate catalogue.

Values are typical datasheet design values, quoted at ``f_spec_ghz``: 1 GHz for FR4, 10 GHz for
the Rogers laminates. Real boards vary with frequency, batch and humidity, which the design report
states. With the dispersive option, the values follow frequency from there (see ``dispersion``).
A custom board has no defaults on purpose: its er and tan d must be given explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Substrate:
    name: str
    er: float
    tand: float
    common_thicknesses_mm: tuple[float, ...] = field(default=())
    f_spec_ghz: float | None = None  # where er and tand are quoted; None: at the design frequency

    def __post_init__(self) -> None:
        if self.er <= 1.0:
            raise ValueError(f"{self.name}: relative permittivity must be > 1, got {self.er}")
        if self.tand < 0:
            raise ValueError(f"{self.name}: loss tangent must be >= 0, got {self.tand}")


CATALOGUE: dict[str, Substrate] = {
    s.name: s
    for s in (
        Substrate("FR4", 4.4, 0.02, (0.8, 1.0, 1.2, 1.6, 2.0), 1.0),
        Substrate("Rogers RO4003C", 3.55, 0.0027, (0.203, 0.305, 0.406, 0.508, 0.813, 1.524), 10.0),
        Substrate("Rogers RO4350B", 3.66, 0.0037, (0.168, 0.254, 0.338, 0.508, 0.762, 1.524), 10.0),
        Substrate("Rogers RT/duroid 5880", 2.2, 0.0009, (0.127, 0.254, 0.381, 0.508, 0.787, 1.575), 10.0),
    )
}


def _norm(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def get(name: str) -> Substrate:
    """Catalogue entry by name, ignoring case, spaces and punctuation (``ro4003c`` works)."""
    wanted = _norm(name)
    for sub in CATALOGUE.values():
        n = _norm(sub.name)
        if wanted in (n, n.removeprefix("rogers"), n.removeprefix("rogersrtduroid")):
            return sub
    raise KeyError(f"unknown substrate {name!r}; known: {', '.join(CATALOGUE)} (or give er and tand)")


def custom(er: float, tand: float, name: str = "Custom") -> Substrate:
    """A user-defined substrate; both values are required."""
    return Substrate(name, er, tand)
