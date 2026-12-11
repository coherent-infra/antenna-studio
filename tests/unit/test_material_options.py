"""Material options: finite-conductivity conductors and dispersive (Djordjevic-Sarkar) boards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeHfss
from typer.testing import CliRunner

from antenna_studio import registry, workflows
from antenna_studio.cli.main import app
from antenna_studio.config.settings import load_settings, save_settings
from antenna_studio.core.geometry import Box, Conductor, Cylinder, Material, with_real_materials
from antenna_studio.core.models import DesignRequest, MaterialOptions
from antenna_studio.materials import conductors
from antenna_studio.materials.dispersion import djordjevic_sarkar
from antenna_studio.reporting import data as report_data
from antenna_studio.solver.aedt.render import METAL_SHEETS, render


# ------------------------------------------------------------------ conductors
@pytest.mark.parametrize(
    ("given", "expected"),
    [("pec", "pec"), ("Copper", "copper"), (" cu ", "copper"), ("aluminum", "aluminium"), ("3.5e7", "3.5e+07")],
)
def test_conductor_names_and_numbers_are_normalised(given: str, expected: str) -> None:
    assert conductors.normalise(given) == expected


def test_a_conductivity_can_be_a_number() -> None:
    assert conductors.normalise(4.1e7) == "4.1e+07"
    assert conductors.conductivity("4.1e+07") == pytest.approx(4.1e7)
    assert conductors.conductivity("copper") == pytest.approx(5.8e7)
    assert conductors.conductivity("pec") is None


@pytest.mark.parametrize("bad", ["tin", "", "1e3", "5e10", True])
def test_unknown_metals_and_non_metal_conductivities_are_refused(bad: Any) -> None:
    with pytest.raises(ValueError, match=r"conductor|conductivity"):
        conductors.normalise(bad)


def test_conductor_labels_read_well() -> None:
    assert conductors.label("pec") == "perfect conductor (lossless)"
    assert conductors.label("copper") == "copper (5.8e+07 S/m)"
    assert conductors.label("3.5e+07") == "3.5e+07 S/m"


# ------------------------------------------------------------------ dispersion
def test_a_board_keeps_its_quoted_values_at_the_quoted_frequency() -> None:
    er, tand = djordjevic_sarkar(4.4, 0.02, 1.0, 1.0)
    assert er == pytest.approx(4.4, rel=1e-9)
    assert tand == pytest.approx(0.02, rel=1e-3)


def test_fr4_permittivity_falls_with_frequency() -> None:
    values = [djordjevic_sarkar(4.4, 0.02, 1.0, f)[0] for f in (0.5, 1, 2.45, 6, 10)]
    assert values == sorted(values, reverse=True)
    assert values[2] == pytest.approx(4.35, abs=0.01)  # about 1 % lower at 2.45 GHz
    assert values[4] == pytest.approx(4.27, abs=0.01)


def test_a_lossless_board_does_not_disperse() -> None:
    assert djordjevic_sarkar(2.2, 0.0, 10.0, 2.0) == (2.2, 0.0)


def test_dispersion_needs_positive_frequencies() -> None:
    with pytest.raises(ValueError, match="positive"):
        djordjevic_sarkar(4.4, 0.02, 0.0, 2.0)


# ------------------------------------------------------------------ requests
def test_catalogue_boards_carry_where_their_values_are_quoted() -> None:
    fr4 = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm")
    assert fr4.substrate is not None and fr4.substrate.f_spec_ghz == 1.0
    ro = DesignRequest.make("patch", "2.45GHz", "RO4003C", "0.813mm")
    assert ro.substrate is not None and ro.substrate.f_spec_ghz == 10.0
    # values given by hand are taken as quoted at the design frequency
    own = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm", er=4.3)
    assert own.substrate is not None and own.substrate.f_spec_ghz is None


def test_the_default_options_are_ideal_and_leave_the_board_alone() -> None:
    req = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm")
    assert req.materials == MaterialOptions()
    assert req.materials.ideal and req.materials.conductivity is None
    assert req.design_substrate is req.substrate


def test_a_dispersive_request_designs_with_the_board_at_f0() -> None:
    req = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm", dispersive=True)
    board = req.design_substrate
    assert board is not None and board.f_spec_ghz == 2.45
    assert board.er == pytest.approx(djordjevic_sarkar(4.4, 0.02, 1.0, 2.45)[0])


# ------------------------------------------------------------------ models
def test_default_options_give_the_same_model_as_before() -> None:
    patch = registry.get("patch")
    plain = patch.model(f0=2.45, substrate="FR4", h=1.6)
    assert plain.conductor is None
    assert all(m.dispersive_at_ghz is None for m in plain.materials)
    assert plain.plan.sweep_type == "Fast"


def test_copper_sets_the_model_conductor_only() -> None:
    patch = registry.get("patch")
    plain = patch.model(f0=2.45, substrate="FR4", h=1.6)
    cu = patch.model(f0=2.45, substrate="FR4", h=1.6, conductor="copper")
    assert cu.conductor == Conductor("copper", 5.8e7)
    assert cu.shapes == plain.shapes and cu.materials == plain.materials and cu.plan == plain.plan


def test_a_dispersive_board_swaps_the_material_and_the_sweep() -> None:
    patch = registry.get("patch")
    plain = patch.model(f0=2.45, substrate="FR4", h=1.6)
    model = patch.model(f0=2.45, substrate="FR4", h=1.6, dispersive=True)
    (mat,) = model.materials
    assert mat == Material("sub_er4p4_td0p02_ds1GHz", 4.4, 0.02, dispersive_at_ghz=1.0)
    assert {s.material for s in model.shapes if isinstance(s, Box)} == {"sub_er4p4_td0p02_ds1GHz"}
    assert model.plan.sweep_type == "Interpolating"  # a fast sweep cannot follow the material
    # the patch is designed for the board at 2.45 GHz (er 4.35, not 4.4): slightly longer
    assert model.variable("patch_L").value > plain.variable("patch_L").value


def test_dispersion_does_nothing_in_free_space() -> None:
    dipole = registry.get("dipole")
    assert dipole.model(f0=2.4, dispersive=True) == dipole.model(f0=2.4)


def test_with_real_materials_refuses_unknown_materials() -> None:
    from antenna_studio.core.errors import DesignInputError

    model = registry.get("patch").model(f0=2.45, substrate="FR4", h=1.6)
    with pytest.raises(DesignInputError, match="no material"):
        with_real_materials(model, dispersive={"nope": Material("x", 4.0, 0.01, 1.0)})


# ------------------------------------------------------------------ rendering
def test_copper_sheets_get_a_finite_conductivity_boundary() -> None:
    h = FakeHfss()
    render(h, registry.get("patch").model(f0=2.45, substrate="FR4", h=1.6, conductor="copper"))
    assert "assign_perfecte_to_sheets" not in h.names()
    (call,) = [c for c in h.calls if c[0] == "assign_finite_conductivity"]
    assert sorted(call[1][0]) == ["Ground", "Patch"]  # the port sheet stays a port
    assert call[2]["conductivity"] == pytest.approx(5.8e7)
    assert call[2]["name"] == METAL_SHEETS


@pytest.mark.parametrize("key", ["dipole", "monopole", "yagi", "horn", "helix"])
def test_metal_solids_and_wires_become_the_chosen_metal(key: str) -> None:
    d = registry.get(key)
    model = d.model(d.request(f0=2.4, conductor="gold"))
    h = FakeHfss()
    render(h, model)
    assert ("add_material", ("metal_4p1e07",), {}) in h.calls
    solids = [c for c in h.calls if c[0] in ("create_box", "create_cylinder") or "xsection_type" in c[2]]
    metal = {c[2]["material"] for c in solids} - {m.name for m in model.materials}
    assert metal == {"metal_4p1e07"}  # never "pec"


def test_pec_stays_pec_by_default() -> None:
    h = FakeHfss()
    d = registry.get("dipole")
    render(h, d.model(f0=2.4))
    assert {c[2]["material"] for c in h.calls if c[0] == "create_cylinder"} == {"pec"}
    assert "assign_finite_conductivity" not in h.names()


def test_a_dispersive_board_is_written_with_the_djordjevic_sarkar_model() -> None:
    h = FakeHfss()
    render(h, registry.get("patch").model(f0=2.45, substrate="FR4", h=1.6, dispersive=True))
    (ds,) = [c for c in h.calls if c[0] == "set_djordjevic_sarkar_model"]
    assert ds[2] == {"dk": 4.4, "df": 0.02, "frequency": pytest.approx(1e9)}
    sweep = next(c for c in h.calls if c[0] == "create_linear_count_sweep")
    assert sweep[2]["sweep_type"] == "Interpolating"


# ------------------------------------------------------------------ settings, CLI, records
def test_settings_keep_the_options(tmp_path: Path) -> None:
    cfg = tmp_path / "config.toml"
    s = load_settings(cfg)
    assert s.materials == MaterialOptions()
    s.materials = MaterialOptions(conductor="Silver", dispersive=True)
    save_settings(s, cfg)
    assert load_settings(cfg).materials == MaterialOptions(conductor="silver", dispersive=True)
    # a CLI option overrides one field and keeps the other
    assert load_settings(cfg, materials={"conductor": "pec"}).materials.dispersive


def test_the_repeat_command_names_the_options() -> None:
    plain = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm")
    assert "--conductor" not in workflows.command_line(plain, "tune")
    real = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm", conductor="copper", dispersive=True)
    assert workflows.command_line(real, "tune").endswith("--conductor copper --dispersive")


def test_the_run_record_describes_the_materials() -> None:
    real = DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm", conductor="copper", dispersive=True)
    s = workflows.material_summary(real)
    assert s["conductor_label"] == "copper (5.8e+07 S/m)" and s["conductivity_s_per_m"] == 5.8e7
    assert s["dispersive"] and s["board_at_f0"]["er"] == pytest.approx(4.3496, abs=1e-3)
    json.dumps(s)


def test_the_report_states_the_materials() -> None:
    d: dict[str, Any] = {"kind": "antenna", "plan": {}, "f0_ghz": 2.45, "substrate": {"name": "FR4"}}
    assert "not included" in report_data._assumptions(d)[0]  # an old run: ideal materials
    d["material_options"] = workflows.material_summary(
        DesignRequest.make("patch", "2.45GHz", "FR4", "1.6mm", conductor="copper", dispersive=True)
    )
    first = report_data._assumptions(d)[0]
    assert "copper" in first and "loss is included" in first and "Djordjevic" in first
    rows = dict(report_data._material_rows(d))
    assert rows["Conductors"].startswith("copper")
    assert "εr = 4.350" in rows["Dielectrics"]


def test_custom_models_take_the_options_with_materials_quoted_at_f0() -> None:
    model = registry.get("patch").model(f0=2.45, substrate="FR4", h=1.6)
    out = workflows.custom_materials(model, MaterialOptions(conductor="copper", dispersive=True), 2.45)
    (mat,) = out.materials
    assert mat.dispersive_at_ghz == 2.45 and mat.er == 4.4
    assert out.conductor == Conductor("copper", 5.8e7)
    assert workflows.custom_materials(model, MaterialOptions(), 2.45) is model


def test_cli_refuses_an_unknown_metal() -> None:
    res = CliRunner().invoke(app, ["build", "patch", "--f0", "2.45GHz", "--conductor", "tin"])
    assert res.exit_code == 1
    assert "unknown conductor 'tin'" in res.output


def test_cli_synth_designs_for_a_dispersive_board() -> None:
    res = CliRunner().invoke(
        app, ["synth", "patch", "--f0", "2.45GHz", "--substrate", "FR4", "--h", "1.6mm", "--dispersive", "--json"]
    )
    assert res.exit_code == 0, res.output
    out = json.loads(res.output)
    assert any("dispersive board" in n for n in out["notes"])


def test_cylinder_names_are_unchanged_for_reports() -> None:
    # the geometry figure reads shape materials: metal solids keep the name "pec" in the model
    model = registry.get("dipole").model(f0=2.4, conductor="copper")
    assert {s.material for s in model.shapes if isinstance(s, Cylinder)} == {"pec"}
