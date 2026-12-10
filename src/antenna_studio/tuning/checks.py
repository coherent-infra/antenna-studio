"""The targets a tuner judged, as data: one :class:`Check` per requirement, for results and reports.

Each tuner's ``checks(result)`` restates its own success rule on the final solve, so a report
shows exactly what the tuner judged: no second definition of the targets.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    name: str  # what is judged, e.g. "Resonance"
    target: str  # the requirement, e.g. "2.45 GHz ± 0.7 %"
    achieved: str  # the measured value, e.g. "2.4482 GHz (−0.07 %)"
    passed: bool | None  # None: reported for information, or not measurable

    def as_dict(self) -> dict[str, object]:
        return {"name": self.name, "target": self.target, "achieved": self.achieved, "passed": self.passed}


MINUS = "−"


def num(x: float, digits: int = 2, sign: bool = False) -> str:
    """A number with a typographic minus: num(-10.04) -> '−10.04'."""
    s = f"{x:+.{digits}f}" if sign else f"{x:.{digits}f}"
    return s.replace("-", MINUS)


def ohms(z: complex) -> str:
    """'82.5 + j23.9 Ω'."""
    return f"{z.real:.1f} {'+' if z.imag >= 0 else MINUS} j{abs(z.imag):.1f} Ω"


def ghz(f: float) -> str:
    return f"{f:.4f} GHz"


def freq_check(name: str, f: float, f0: float, tol: float) -> Check:
    err = (f - f0) / f0
    return Check(
        name,
        f"{f0:g} GHz ± {100 * tol:.2g} %",
        f"{ghz(f)} ({num(100 * err, 2, sign=True)} %)",
        abs(err) <= tol,
    )


def at_most(name: str, value: float | None, limit: float, unit: str = "dB") -> Check:
    target = f"≤ {num(limit, 1) if limit % 1 else f'{limit:g}'.replace('-', MINUS)} {unit}"
    if value is None:
        return Check(name, target, "not measured", None)
    return Check(name, target, f"{num(value)} {unit}", value <= limit)


def at_least(name: str, value: float | None, limit: float, unit: str) -> Check:
    target = f"≥ {f'{limit:g}'.replace('-', MINUS)} {unit}"
    if value is None:
        return Check(name, target, "not measured", None)
    return Check(name, target, f"{num(value)} {unit}", value >= limit)


def info(name: str, achieved: str, target: str = "for information") -> Check:
    return Check(name, target, achieved, None)
