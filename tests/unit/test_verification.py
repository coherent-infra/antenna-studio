"""Verification records cover every buildable variant, and the docs table matches them."""

from __future__ import annotations

from pathlib import Path

from antenna_studio import registry, verification

DOC = Path(__file__).parents[2] / "docs" / "verification.md"


def _variants() -> list[str]:
    return [v for a in registry.all_antennas() for v in a.variants()]


def test_every_buildable_variant_has_a_record() -> None:
    missing = [v for v in _variants() if v not in verification.RECORDS]
    assert not missing, f"add a record to antenna_studio/verification.py for {missing}"


def test_no_record_for_a_variant_that_does_not_build() -> None:
    assert set(verification.RECORDS) <= set(_variants())


def test_verified_records_name_the_run() -> None:
    for r in verification.RECORDS.values():
        if r.status == "verified":
            assert "AEDT" in r.detail and "GHz" in r.detail, r.variant


def test_docs_table_matches_the_records() -> None:
    assert verification.markdown_table() in DOC.read_text(encoding="utf-8"), (
        "docs/verification.md is out of date: paste the output of `python -m antenna_studio.verification`"
    )


def test_variants_follow_the_request(sketch_antenna: object) -> None:
    dipole = registry.get("dipole")
    assert dipole.variant(dipole.request(f0=2.4)) == "dipole-wire"
    assert dipole.variant(dipole.request(f0=2.4, substrate="FR4", h=1.6)) == "dipole-printed"
    array = registry.get("patch_array")
    assert array.variant(array.request(f0=2.4, substrate="FR4", h=1.6, n_elements=2)) == "patch_array-1x2"
    assert registry.get("uslot_patch").variants() == ("uslot_patch",)
    assert registry.get("sketch").variants() == ()  # no solver model
