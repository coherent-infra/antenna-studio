"""Solved frequency responses and the figures of merit read from them."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from antenna_studio.constants import Z0_OHM

FloatArray = npt.NDArray[np.float64]
ComplexArray = npt.NDArray[np.complex128]

_HZ_PER: dict[str, float] = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9, "thz": 1e12}


def to_ghz_array(values: npt.ArrayLike, unit: str) -> FloatArray:
    """Convert frequencies in ``unit`` (as reported by the solver) to GHz. Unknown units are an error."""
    try:
        scale = _HZ_PER[unit.strip().lower()] / 1e9
    except KeyError:
        raise ValueError(f"unknown frequency unit {unit!r}") from None
    return np.asarray(values, dtype=float) * scale


@dataclass(frozen=True)
class PortResponse:
    """Reflection at one port over a sweep. ``zin`` is the input impedance, when the solver gave it."""

    f_ghz: FloatArray
    s11_db: FloatArray
    zin: ComplexArray | None = None

    def __post_init__(self) -> None:
        if self.f_ghz.shape != self.s11_db.shape or self.f_ghz.ndim != 1 or self.f_ghz.size < 2:
            raise ValueError("frequency and S11 must be 1-D arrays of the same length (>= 2)")
        if self.zin is not None and self.zin.shape != self.f_ghz.shape:
            raise ValueError("Zin must have one value per frequency")

    @classmethod
    def from_zin(cls, f_ghz: npt.ArrayLike, zin: npt.ArrayLike, z0: float = Z0_OHM) -> PortResponse:
        """Build a response from input impedance alone (S11 follows from it)."""
        z = np.asarray(zin, dtype=complex)
        gamma = (z - z0) / (z + z0)
        return cls(np.asarray(f_ghz, dtype=float), 20 * np.log10(np.maximum(np.abs(gamma), 1e-12)), z)

    # ---------------------------------------------------------- figures of merit
    @property
    def i_min(self) -> int:
        return int(np.argmin(self.s11_db))

    def dip_near(self, f_ghz: float, within_db: float = 1.5) -> int:
        """Index of the S11 dip nearest ``f_ghz`` among dips no more than ``within_db`` above the deepest.

        A feed network or a second mode can add a dip far from the design frequency that is a
        fraction of a dB deeper than the one being tuned; following it would wreck the length.

        The sweep's first and last samples are not dips: S11 still falling at the edge of the sweep
        says nothing about where it turns. They count only when there is no dip inside the sweep.
        """
        s = self.s11_db
        inner = [i for i in range(1, s.size - 1) if s[i] <= s[i - 1] and s[i] <= s[i + 1]]
        if not inner:
            return self.i_min
        floor = min(float(s[i]) for i in inner) + within_db
        dips = [i for i in inner if s[i] <= floor]
        return min(dips, key=lambda i: abs(self.f_ghz[i] - f_ghz))

    def dip_freq(self, i: int) -> float:
        """Frequency of the dip at sample ``i``, refined with a parabola through the three nearest points."""
        if 0 < i < self.f_ghz.size - 1:
            y0, y1, y2 = self.s11_db[i - 1 : i + 2]
            den = y0 - 2 * y1 + y2
            if den > 0:
                shift = 0.5 * (y0 - y2) / den
                step = 0.5 * (self.f_ghz[i + 1] - self.f_ghz[i - 1])
                return float(self.f_ghz[i] + shift * step)
        return float(self.f_ghz[i])

    @property
    def f_res_ghz(self) -> float:
        """Frequency of the deepest S11 dip."""
        return self.dip_freq(self.i_min)

    @property
    def s11_min_db(self) -> float:
        return float(self.s11_db[self.i_min])

    def s11_at(self, f_ghz: float) -> float:
        return float(np.interp(f_ghz, self.f_ghz, self.s11_db))

    def zin_at(self, f_ghz: float) -> complex | None:
        if self.zin is None:
            return None
        re = np.interp(f_ghz, self.f_ghz, self.zin.real)
        im = np.interp(f_ghz, self.f_ghz, self.zin.imag)
        return complex(re, im)

    def band(self, level_db: float = -10.0, i: int | None = None) -> tuple[float, float] | None:
        """Edges of the contiguous band around the dip at ``i`` (default: the deepest) where S11 <= ``level_db``."""
        f, s = self.f_ghz, self.s11_db
        i = self.i_min if i is None else i
        if s[i] > level_db:
            return None
        lo = i
        while lo > 0 and s[lo - 1] <= level_db:
            lo -= 1
        hi = i
        while hi < s.size - 1 and s[hi + 1] <= level_db:
            hi += 1

        def cross(a: int, b: int) -> float:  # level crossing between samples a and b
            if s[a] == s[b]:
                return float(f[a])
            return float(f[a] + (level_db - s[a]) * (f[b] - f[a]) / (s[b] - s[a]))

        f_lo = cross(lo - 1, lo) if lo > 0 else float(f[0])
        f_hi = cross(hi, hi + 1) if hi < s.size - 1 else float(f[-1])
        return f_lo, f_hi
