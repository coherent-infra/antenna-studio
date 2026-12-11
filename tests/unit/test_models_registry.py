from __future__ import annotations

import pytest

import antenna_studio
from antenna_studio.core import registry
from antenna_studio.core.errors import DesignInputError, UnknownAntennaError
from antenna_studio.core.models import DesignRequest, SynthesisResult
from antenna_studio.core.units import to_ghz, to_mm
from antenna_studio.materials import substrates


@pytest.mark.parametrize(
    ("text", "ghz"), [("2.45GHz", 2.45), ("2450 MHz", 2.45), ("2.45e9Hz", 2.45), (3, 3.0), ("5.8", 5.8)]
)
def test_to_ghz(text: str | float, ghz: float) -> None:
    assert to_ghz(text) == pytest.approx(ghz)


@pytest.mark.parametrize(("text", "mm"), [("1.6mm", 1.6), ("62mil", 1.5748), ("0.16 cm", 1.6), (1.6, 1.6)])
def test_to_mm(text: str | float, mm: float) -> None:
    assert to_mm(text) == pytest.approx(mm)


@pytest.mark.parametrize("bad", ["fast", "2.4 parsecs", True])
def test_units_reject_garbage(bad: object) -> None:
    with pytest.raises(ValueError, match=r"cannot read|boolean|unknown frequency unit"):
        to_ghz(bad)  # type: ignore[arg-type]


def test_substrate_lookup_is_forgiving() -> None:
    assert substrates.get("ro4003c").name == "Rogers RO4003C"
    assert substrates.get("RT/duroid 5880").er == 2.2
    assert substrates.get("fr-4").name == "FR4"
    with pytest.raises(KeyError):
        substrates.get("unobtainium")


def test_custom_substrate_needs_er_and_tand() -> None:
    """No silent default values for a custom board."""
    with pytest.raises(ValueError, match="er and tand"):
        DesignRequest.make("patch", 2.45, substrate="Custom", h=1.6)
    r = DesignRequest.make("patch", 2.45, substrate="Custom", h=1.6, er=6.15, tand=0.0027)
    assert r.substrate is not None and r.substrate.er == 6.15


def test_catalogue_values_can_be_overridden() -> None:
    r = DesignRequest.make("patch", "2.45GHz", substrate="FR4", h="1.6mm", er=4.3)
    assert r.substrate is not None and (r.substrate.er, r.substrate.tand) == (4.3, 0.02)


def test_free_space_request() -> None:
    r = DesignRequest.make("dipole", 1.0)
    assert r.free_space


@pytest.mark.parametrize("name", ["cp_patch", "CP Patch", "cp-patch", "CPPATCH"])
def test_registry_aliases(name: str) -> None:
    assert registry.get(name).key == "cp_patch"


def test_registry_yagi_uda_label() -> None:
    assert registry.get("Yagi-Uda") is registry.get("yagi")


def test_unknown_antenna() -> None:
    with pytest.raises(UnknownAntennaError, match="available"):
        registry.get("fractal-tree")


def test_registry_has_all_17_types() -> None:
    assert {d.label for d in registry.all_antennas()} == {
        "Patch", "CP Patch", "U-slot Patch", "Patch Array", "MIMO", "EBG Patch", "Reconfigurable", "Rectenna",
        "Dipole", "Monopole", "Yagi-Uda", "BSFA", "Vivaldi", "LPDA", "Slot", "Horn", "Helix",
    }  # fmt: skip


def test_ports_metadata() -> None:
    """The port count is per antenna, not a global constant."""
    assert registry.get("mimo").ports == 2
    assert registry.get("patch").ports == 1


def test_printed_antenna_needs_substrate() -> None:
    with pytest.raises(DesignInputError, match="substrate"):
        registry.get("patch").synthesize(f0=2.45)


def test_metal_antenna_ignores_substrate_with_note() -> None:
    res = registry.get("horn").synthesize(f0=10.0, substrate="FR4", h=1.6)
    assert any("ignored" in n for n in res.notes)


@pytest.mark.parametrize(
    ("key", "params"),
    [
        ("yagi", {"n_directors": 0}),
        ("yagi", {"n_directors": 11}),
        ("helix", {"n_turns": 2}),
        ("horn", {"gain_db": 30}),
        ("patch_array", {"n_elements": 3}),
        ("rectenna", {"r_ohm": 0}),
        ("patch", {"bogus": 1}),
    ],
)
def test_parameter_ranges(key: str, params: dict[str, float]) -> None:
    d = registry.get(key)
    kw = {} if d.substrate_use.value != "required" else {"substrate": "FR4", "h": 1.6}
    with pytest.raises(DesignInputError):
        d.synthesize(f0=3.0, **kw, **params)


def test_bsfa_band_start_below_notch() -> None:
    d = registry.get("bsfa")
    with pytest.raises(DesignInputError, match="20 %"):
        d.synthesize(f0=5.5, substrate="FR4", h=1.6, f_start_ghz=5.0)
    assert d.synthesize(f0=5.5, substrate="FR4", h=1.6, f_start_ghz=3.1)["strip_len_mm"] > 0


def test_reconfigurable_ratio() -> None:
    d = registry.get("reconfigurable")
    with pytest.raises(DesignInputError, match=r"1\.1 to 2"):
        d.synthesize(f0=3.0, substrate="FR4", h=1.6, f_on_ghz=2.9)
    assert d.synthesize(f0=3.0, substrate="FR4", h=1.6, f_on_ghz=2.4)["ext_L_mm"] > 0


def test_synthesis_result_access() -> None:
    res = antenna_studio.registry.get("patch").synthesize(f0="2.45GHz", substrate="FR4", h="1.6mm")
    assert isinstance(res, SynthesisResult)
    assert res.patch_L_mm == res["patch_L_mm"]
    assert list(res.values())[1] == res.patch_L_mm  # Mapping API is not shadowed
    assert dict(res)["inset_depth_mm"] > 0
    with pytest.raises(AttributeError):
        _ = res.not_a_dimension
