"""Which antenna variants have been checked in a real HFSS solve, and how.

A variant is *verified* when it was built, solved and tuned in a real HFSS and met its targets;
the record says which AEDT, when, and what came out. Everything else that builds is
*unverified*: it is shipped and can be run, but nobody has yet confirmed its results. Each
unverified record says why, so a contributor with the right HFSS licence can close the gap.

How to verify a variant, and the same table for humans: ``docs/verification.md``. A test keeps
the two in step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Status = Literal["verified", "unverified"]


@dataclass(frozen=True)
class Verification:
    variant: str
    status: Status
    detail: str  # the verifying run (AEDT, date, case, result), or why it is unverified


_STUDENT = "AEDT 2025 R2 Student, 2026-12-09"

RECORDS: dict[str, Verification] = {
    v.variant: v
    for v in (
        Verification("patch", "verified", f"{_STUDENT}: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.408 GHz, S11 -16.5 dB"),
        Verification("dipole-wire", "verified", f"{_STUDENT}: 2.4 GHz; 2 solves, 2.393 GHz, S11 -16.9 dB"),
        Verification(
            "dipole-printed", "verified", f"{_STUDENT}: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.389 GHz, S11 -60.6 dB"
        ),
        Verification("monopole-wire", "verified", f"{_STUDENT}: 2.4 GHz; 2 solves, 2.400 GHz, S11 -21.8 dB"),
        Verification(
            "monopole-printed",
            "verified",
            f"{_STUDENT}: FR4 1.6 mm, 2.4 GHz; 1 solve, S11 -12.4 dB at 2.4 GHz, -10 dB band 1.68-2.85 GHz",
        ),
        Verification("yagi-wire", "verified", f"{_STUDENT}: 3 directors, 2.4 GHz; 2 solves, 2.414 GHz, S11 -24.3 dB"),
        Verification(
            "yagi-printed",
            "verified",
            f"{_STUDENT}: FR4 1.6 mm, 3 directors, 2.4 GHz; 3 solves, 2.409 GHz, S11 -15.3 dB",
        ),
        Verification(
            "patch_array-1x2",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 5 solves, 2.409 GHz, S11 -20.1 dB "
            "(-17.5 dB at 2.400 GHz)",
        ),
        Verification(
            "patch_array-1x4",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.400 GHz, S11 -25.5 dB",
        ),
        Verification(
            "cp_patch",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, axial ratio 1.43 dB RHCP and "
            "S11 -13.5 dB at 2.400 GHz",
        ),
        Verification(
            "slot",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 6 solves, 2.423 GHz, S11 -30.6 dB "
            "(-23.8 dB at 2.400 GHz)",
        ),
        Verification(
            "vivaldi",
            "unverified",
            "builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10) but misses its targets: on FR4 "
            "1.6 mm at 2.4 GHz the synthesized flare is too small (lower -10 dB edge about 3 GHz even at 2x "
            "size), and the best shape covers about 76% of 2.4-7.2 GHz with a worst in-band point of -7.5 dB "
            "(targets 90% and -8 dB). Larger boards exceed the Student mesh limit; it needs a full licence "
            "or a wider flare in the synthesis.",
        ),
        Verification(
            "bsfa",
            "unverified",
            "builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): on FR4 1.6 mm the stubs put the "
            "notch at 5.49 GHz (S11 -1.2 dB) in 2 solves, but the UWB band around it is not matched (S11 -5 "
            "to -8 dB from 3.1 to 6.5 GHz; matched only from 6.9 GHz). The half-disc and ground need "
            "tuning for the band, which the stub tuner does not do yet.",
        ),
        Verification(
            "mimo",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, 2.403 GHz, S11 -11.0 dB, "
            "worst S21 within 3% of f0 -24.6 dB",
        ),
        Verification(
            "rectenna",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.45 GHz, 150 ohm || 0.18 pF rectifier; 7 solves, "
            "Zin 82.5+23.9j ohm at f0, 93.5% power transfer",
        ),
        Verification(
            "reconfigurable",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz OFF / 1.9 GHz ON; 4 solves, OFF 2.396 GHz "
            "(S11 -10.1 dB), ON 1.902 GHz (S11 -10.9 dB)",
        ),
        Verification(
            "lpda",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: 1-2 GHz; 2 solves, 92% of the band below -10 dB from 0.90 GHz, "
            "worst in-band point -6.1 dB",
        ),
        Verification(
            "horn",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: 10 GHz, WR-90, 15 dBi target; 2 solves, peak gain 15.37 dBi, "
            "S11 -20.3 dB at f0",
        ),
        Verification(
            "uslot_patch",
            "unverified",
            "builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): probe-fed on 3.175 mm RT/duroid 5880 "
            "at 5.8 GHz, the two modes sit near 4.9-5.1 GHz and 6.4-6.9 GHz and do not close up to one band "
            "with the slot and patch dimensions (best: -31 dB at 5.0 GHz, -10 dB from 4.91 to 5.10 GHz; target "
            "5.37-6.24 GHz). The board is 0.061 lambda0 thick; the technique is usually used at about 0.08.",
        ),
        Verification(
            "helix",
            "unverified",
            "builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): at 2.4 GHz with 6 turns the S11 "
            "minimum is at 2.39 GHz and the boresight axial ratio 1.5-1.9 dB, but the best S11 near f0 stays "
            "at -7.3 to -7.7 dB (target -10 dB): a plain helix is about 140 ohm, which the first-turn height "
            "alone cannot bring to 50 ohm. It needs a matching section (see the roadmap).",
        ),
        Verification(
            "ebg_patch",
            "verified",
            f"{_STUDENT}: FR4 1.6 mm, 2.4 GHz; 7 solves, 2.403 GHz, S11 -17.7 dB, peak gain 3.50 -> 3.72 dBi",
        ),
    )
}

NOT_YET = "not yet solved in HFSS"


def lookup(variant: str) -> Verification:
    return RECORDS.get(variant, Verification(variant, "unverified", NOT_YET))


def markdown_table() -> str:
    """The table in docs/verification.md, from RECORDS: run ``python -m antenna_studio.verification``."""
    from antenna_studio.core import registry

    lines = ["| Variant | Status | Verifying run, or what is missing |", "|---|---|---|"]
    for a in registry.all_antennas():
        for v in a.variants():
            r = lookup(v)
            lines.append(f"| `{v}` | {r.status} | {r.detail} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(markdown_table())
