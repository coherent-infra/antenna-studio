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
            "unverified",
            "builds and solves in AEDT 2025 R2 Student (2026-12-09) but does not tune yet: at 2.4 GHz on "
            "FR4 1.6 mm the patches resonate near f0 but match poorly (S11 about -4.7 dB there), and the "
            "deepest dip is a feed-network resonance near 1.8 GHz, which the tuner refuses to chase. "
            "The feed network needs work (see the roadmap).",
        ),
        Verification(
            "patch_array-1x4",
            "unverified",
            "builds in HFSS; solving it needs more mesh (about 66,000 elements at 2.4 GHz on FR4) than the "
            "Ansys Student licence allows, so it needs a full licence. It shares the 1x2's feed design, "
            "which does not tune yet.",
        ),
        Verification(
            "cp_patch",
            "verified",
            "AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, axial ratio 0.45 dB RHCP and "
            "S11 -11.8 dB at 2.400 GHz",
        ),
        Verification(
            "slot",
            "unverified",
            "builds and solves in AEDT 2025 R2 Student (2026-12-10) but does not tune yet: on FR4 1.6 mm at "
            "2.4 GHz the slot resonates at f0 and the stub cancels the reactance, but the feed offset runs out "
            "at about 150 ohm, and the transformer step diverges because the crossing impedance is "
            "de-embedded with an ideal-line model (best: S11 -14 dB at 2.58 GHz). See the roadmap.",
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
