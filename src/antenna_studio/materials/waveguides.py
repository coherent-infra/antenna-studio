"""Standard rectangular waveguides (EIA WR designations) and band selection."""

from __future__ import annotations

import math
from dataclasses import dataclass

from antenna_studio.constants import C_MM_GHZ


@dataclass(frozen=True)
class Waveguide:
    name: str
    a_mm: float
    b_mm: float
    f_min_ghz: float
    f_max_ghz: float

    @property
    def te10_cutoff_ghz(self) -> float:
        return C_MM_GHZ / (2 * self.a_mm)


WAVEGUIDES: tuple[Waveguide, ...] = tuple(
    Waveguide(*row)
    for row in (
        ("WR975", 247.650, 123.825, 0.75, 1.12),
        ("WR770", 195.580, 97.790, 0.96, 1.45),
        ("WR650", 165.100, 82.550, 1.12, 1.70),
        ("WR510", 129.540, 64.770, 1.45, 2.20),
        ("WR430", 109.220, 54.610, 1.70, 2.60),
        ("WR340", 86.360, 43.180, 2.20, 3.30),
        ("WR284", 72.136, 34.036, 2.60, 3.95),
        ("WR229", 58.166, 29.083, 3.30, 4.90),
        ("WR187", 47.549, 22.149, 3.95, 5.85),
        ("WR159", 40.386, 20.193, 4.90, 7.05),
        ("WR137", 34.849, 15.799, 5.85, 8.20),
        ("WR112", 28.499, 12.624, 7.05, 10.00),
        ("WR90", 22.860, 10.160, 8.20, 12.40),
        ("WR75", 19.050, 9.525, 10.00, 15.00),
        ("WR62", 15.799, 7.899, 12.40, 18.00),
        ("WR51", 12.954, 6.477, 15.00, 22.00),
        ("WR42", 10.668, 4.318, 18.00, 26.50),
        ("WR28", 7.112, 3.556, 26.50, 40.00),
    )
)


def pick_waveguide(f0_ghz: float) -> Waveguide:
    """Standard guide whose recommended band contains f0 (closest band centre, on a log scale).

    Outside every standard band a custom guide is returned with a = 0.72 λ and b = 0.36 λ,
    which keeps f0 at 1.39 × the TE10 cutoff.
    """
    fits = [w for w in WAVEGUIDES if w.f_min_ghz <= f0_ghz <= w.f_max_ghz]
    if fits:
        return min(fits, key=lambda w: abs(math.log(f0_ghz / math.sqrt(w.f_min_ghz * w.f_max_ghz))))
    lam = C_MM_GHZ / f0_ghz
    return Waveguide("custom", 0.72 * lam, 0.36 * lam, 0.0, 0.0)
