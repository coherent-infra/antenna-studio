"""Custom antennas from a JSON specification: units, checking, translation to a model, the CLI."""

from __future__ import annotations

import copy
import json
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from antenna_studio.cli.main import app
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import Polygon
from antenna_studio.custom.build import CustomTuner, SpecError, load
from antenna_studio.custom.units import LENGTH, PLAIN, UNIT_VAR, to_model
from antenna_studio.tuning.resonance import TuneResult

EXAMPLE = json.loads((files("antenna_studio.custom") / "examples" / "inset_patch.json").read_text(encoding="utf-8"))
DIMS = {"W": LENGTH, "L": LENGTH, "k": PLAIN}


def spec(**changes: Any) -> dict[str, Any]:
    s = copy.deepcopy(EXAMPLE)
    s.update(changes)
    return s


# ------------------------------------------------------------------ units
@pytest.mark.parametrize(
    ("text", "want", "expected"),
    [
        ("W/2 + 10", LENGTH, f"W / 2 + 10 * {UNIT_VAR}"),
        ("-W/2 - 0.5", LENGTH, f"-W / 2 - 0.5 * {UNIT_VAR}"),
        ("k*W + L", LENGTH, "k * W + L"),
        ("W/L + 1", PLAIN, "W / L + 1"),  # a ratio of lengths is a plain number
        ("max(W, 5)", LENGTH, f"max(W, 5 * {UNIT_VAR})"),
        ("sqrt(k)*L", LENGTH, "sqrt(k) * L"),
        ("10/4", LENGTH, 2.5),  # no names: a constant in model units
    ],
)
def test_plain_numbers_next_to_lengths_become_millimetres(text: str, want: int, expected: str | float) -> None:
    assert to_model(text, DIMS, want)[0] == expected


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("W + k", "adds a length to a plain number"),
        ("W*L", "multiplies two lengths"),
        ("sin(W)", "takes a plain number"),
        ("k/W", "divides a plain number by a length"),
        ("W**2", "powers are not allowed"),
        ("W + Q", "unknown name 'Q'"),
        ("k + 1", "is a plain number but a length is needed"),
        ("__import__('os')", "only numbers"),
    ],
)
def test_mixed_dimensions_are_refused(text: str, why: str) -> None:
    with pytest.raises(DesignInputError, match=why):
        to_model(text, DIMS, LENGTH)


# ------------------------------------------------------------------ the example
def test_the_example_becomes_a_tunable_model() -> None:
    d = load(EXAMPLE)
    m = d.model
    sw = m.variable("sw")
    assert sw.expr == f"pw + 24 * {UNIT_VAR}" and sw.value == pytest.approx(61.3)
    assert m.variable(UNIT_VAR).value == 1.0 and m.variables[0].name == UNIT_VAR  # created before it is used
    # a derived variable follows a tuned one, and cannot itself be set
    assert m.values(pl=30.0)["sl"] == pytest.approx(15.5 + 30.0 + 14)
    with pytest.raises(DesignInputError, match="derived"):
        m.values(sl=50.0)
    (port,) = m.ports
    assert (port.start, port.end) == ((0.0, -15.5, 0.0), (0.0, -15.5, 1.6))  # across the sheet, along +z
    assert isinstance(m.shape("Ground"), Polygon) and m.shape("Ground").conductor
    assert not m.shape("Port1").conductor
    t = d.tuner()
    assert t.knobs == ["pl", "iy"] and t.band is None and t.target_db == -15
    assert [(v.name, v.frequency, v.lo, v.hi) for v in t.variables] == [("pl", True, 22, 36), ("iy", False, 3, 16)]
    assert m.plan.f_adapt_ghz == 2.45 and m.plan.sweep_type == "Fast"
    assert d.warnings == []


# ------------------------------------------------------------------ problems
def test_every_problem_is_reported_at_once() -> None:
    s = spec()
    s["variables"]["bad"] = {"value": "pw + k9"}  # unknown name
    s["variables"]["loop_a"] = {"value": "loop_b + 1"}
    s["variables"]["loop_b"] = {"value": "loop_a + 1"}
    s["objects"][0]["material"] = "rogers"  # not defined
    s["pec"] = ["Ground", "Patch", "Nothing"]
    with pytest.raises(SpecError) as e:
        load(s)
    text = "\n".join(e.value.problems)
    assert "variables.bad" in text and "unknown name 'k9'" in text
    assert "loop_a" in text and "cycle" in text
    assert "objects.Sub: material 'rogers' is not defined" in text
    assert "pec: 'Nothing' is not an object" in text


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: s["variables"]["pl"].update(value="pw*0.77"), "plain number as its value"),
        (lambda s: s["variables"]["iy"].update(min=12), "min < value < max"),
        (lambda s: s.update(ports=[]), "ports"),
        (lambda s: s.update(band=[3.0, 2.0]), "low < high"),
        (lambda s: s["pec"].append("Port1"), "must not be listed in 'pec'"),
        (lambda s: s.update(colour="red"), "colour"),
        (lambda s: s["objects"][2].update(type="sphere"), "objects.2"),
        (lambda s: s["ports"][0].update(axis="YPos"), "no extent along Y"),
    ],
)
def test_specific_problems(change: Any, message: str) -> None:
    s = spec()
    change(s)
    with pytest.raises(SpecError, match=message):
        load(s)


def test_a_tuned_variable_must_not_move_the_port() -> None:
    s = spec()
    s["variables"]["fl"].update(value=15.5, min=10, max=20, tune=True)  # the port sits at y = -fl
    with pytest.raises(SpecError, match=r"moves with tuned variable\(s\) \['fl'\]"):
        load(s)
    s = spec()  # also through a derived variable
    s["variables"]["fl"] = {"value": "fl0 + 0"}
    s["variables"]["fl0"] = {"value": 15.5, "min": 10, "max": 20, "tune": True}
    with pytest.raises(SpecError, match=r"\['fl0'\] \(through fl\)"):
        load(s)


def test_no_tuned_variable_can_build_but_not_tune() -> None:
    s = spec()
    for v in s["variables"].values():
        v.pop("tune", None)
    d = load(s)
    assert any("no variable is marked 'tune'" in w for w in d.warnings)
    with pytest.raises(DesignInputError, match="nothing to tune"):
        d.tuner()


# ------------------------------------------------------------------ objects and operations
def test_repeats_rectangles_and_cuts() -> None:
    s = spec()
    s["objects"].append(
        {"name": "Via", "type": "cylinder", "axis": "Z", "origin": ["-pw/2 + 2", -10, 0], "radius": 0.4,
         "height": "h", "material": "pec", "repeat": {"count": 3, "offset": [5, 0, 0]}}
    )  # fmt: skip
    s["objects"].append({"name": "Slot", "type": "rectangle", "plane": "XY", "origin": [-1, 5, "h"], "size": [2, 8]})
    s["objects"].append({"name": "Wall", "type": "rectangle", "plane": "ZX", "origin": [0, 30, 0], "size": [2, 4]})
    s["pec"].append("Wall")
    s["operations"] = [{"op": "subtract", "blank": "Patch", "tools": ["Slot"]}]
    m = load(s).model
    vias = [m.shape(f"Via{i}") for i in (1, 2, 3)]
    xs = [m.points(v)[0][0] + 0.4 for v in vias]  # bounding corner + radius = centre
    assert xs == pytest.approx([-16.65, -11.65, -6.65])
    assert [c.blank for c in m.cuts] == ["Patch"] and m.cuts[0].tools == ("Slot",)
    wall = m.points(m.shape("Wall"))  # ZX: first size along z, second along x
    assert {p[2] for p in wall} == {0.0, 2.0} and {p[0] for p in wall} == {0.0, 4.0}


# ------------------------------------------------------------------ the gain target
def test_a_gain_target_is_a_requirement() -> None:
    from antenna_studio.core.results import PortResponse

    t = CustomTuner(2.45, (), gain_dbi=6.0)
    import numpy as np

    f = np.linspace(2, 3, 11)
    r = PortResponse(f, np.full_like(f, -20.0))
    res = TuneResult(True, {}, r, [], "met", measured={"peak_gain_dbi": 5.2})
    (gain,) = [c for c in t.checks(res) if c.name == "Peak gain"]
    assert gain.passed is False and gain.target == "≥ 6 dBi"


# ------------------------------------------------------------------ CLI
def test_cli_spec_check_and_example(tmp_path: Path) -> None:
    runner = CliRunner()
    path = tmp_path / "patch.json"
    ok = runner.invoke(app, ["spec", "example", "--out", str(path)])
    assert ok.exit_code == 0 and json.loads(path.read_text(encoding="utf-8"))["f0"] == 2.45
    good = runner.invoke(app, ["spec", "check", str(path)])
    assert good.exit_code == 0 and "specification OK" in good.output and "pl" in good.output
    bad_spec = spec()
    bad_spec["variables"]["iy"]["min"] = 12
    bad_spec["objects"][0]["material"] = "rogers"
    path.write_text(json.dumps(bad_spec), encoding="utf-8")
    bad = runner.invoke(app, ["spec", "check", str(path), "--json"])
    assert bad.exit_code == 1
    problems = json.loads(bad.output)["problems"]
    assert len(problems) == 1 and "min < value < max" in problems[0]  # schema problems come first
    path.write_text("{ not json", encoding="utf-8")
    broken = runner.invoke(app, ["spec", "check", str(path)])
    assert broken.exit_code == 1 and "not valid JSON" in broken.output


def test_cli_refuses_antenna_options_with_a_specification(tmp_path: Path) -> None:
    path = tmp_path / "patch.json"
    path.write_text(json.dumps(EXAMPLE), encoding="utf-8")
    out = CliRunner().invoke(app, ["tune", str(path), "--f0", "2.4GHz"])
    assert out.exit_code == 1 and "set them in the .json" in out.output
    missing = CliRunner().invoke(app, ["tune", str(tmp_path / "nope.json")])
    assert missing.exit_code == 1 and "not found" in missing.output
    no_f0 = CliRunner().invoke(app, ["tune", "patch"])
    assert no_f0.exit_code == 1 and "--f0 is required" in no_f0.output
