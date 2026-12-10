"""tune-project: reading .aedt files, the general tuner, and the command's inputs (no solver needed)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from typer.testing import CliRunner

from antenna_studio.cli.main import _parse_var, app
from antenna_studio.core.aedt_file import read_project, split_value
from antenna_studio.core.errors import DesignInputError, RunCancelledError, SolverError
from antenna_studio.core.results import PortResponse
from antenna_studio.solver.aedt.backend import ProjectSolver
from antenna_studio.tuning.project import ProjectTuner, TunedVar
from antenna_studio.workflows import ProjectRequest, TunedVarSpec, _project_ranges, _stoppable, run_project

AEDT_TEXT = """$begin 'AnsoftProject'
\t$begin 'Properties'
\t\tVariableProp('$sub_er', 'UD', '', '4.4')
\t$end 'Properties'
\t$begin 'HFSSModel'
\t\tName='Patch'
\t\tSolutionType='HFSS Modal Network'
\t\t$begin 'Properties'
\t\t\tVariableProp('L', 'UD', '', '28mm')
\t\t\tVariableProp('W', 'UD', '', '37.3mm')
\t\t\tVariableProp('y0', 'UD', '', '10mm')
\t\t\tVariableProp('Wg', 'UD', '', 'W + 20mm')
\t\t$end 'Properties'
\t\t$begin 'Setup1'
\t\t\tSetupType='HfssDriven'
\t\t$end 'Setup1'
\t\t$begin 'P1'
\t\t\tBoundType='Lumped Port'
\t\t$end 'P1'
\t\tVariableProp('L', 'UD', '', '99mm')
\t$end 'HFSSModel'
\t$begin 'HFSSModel'
\t\tName='Horn'
\t\tSolutionType='HFSS Modal Network'
\t\t$begin 'WG'
\t\t\tBoundType='Wave Port'
\t\t$end 'WG'
\t$end 'HFSSModel'
$end 'AnsoftProject'
"""


@pytest.fixture
def aedt(tmp_path: Path) -> Path:
    p = tmp_path / "my antenna.aedt"
    p.write_text(AEDT_TEXT, encoding="utf-8")
    return p


# ------------------------------------------------------------------ .aedt reader
@pytest.mark.parametrize(
    ("text", "want"),
    [("12.5mm", (12.5, "mm")), ("4.4", (4.4, "")), (" -3e-1 mil ", (-0.3, "mil")), ("90deg", (90.0, "deg"))],
)
def test_split_value_reads_numbers_with_units(text: str, want: tuple[float, str]) -> None:
    assert split_value(text) == want


@pytest.mark.parametrize("text", ["W/2 + 1mm", "12GHz", "abc", ""])
def test_split_value_rejects_expressions_and_other_units(text: str) -> None:
    assert split_value(text) is None


def test_read_project_lists_designs_variables_setups_and_ports(aedt: Path) -> None:
    info = read_project(aedt)
    assert info.variables == {"$sub_er": "4.4"}
    assert [d.name for d in info.designs] == ["Patch", "Horn"]
    patch = info.designs[0]
    assert patch.variables == {"L": "28mm", "W": "37.3mm", "y0": "10mm", "Wg": "W + 20mm"}  # first L wins
    assert patch.setups == ["Setup1"]
    assert patch.ports == ["P1"]
    assert info.designs[1].ports == ["WG"]
    assert info.design(None) is patch
    assert info.design("Horn") is info.designs[1]
    assert info.design("nope") is None


# ------------------------------------------------------------------ the tuner
class FakePatch:
    """A parallel RLC resonator: L sets the frequency, y0 the resistance (50 ohm at y0 = 7.5)."""

    def __init__(self, q: float = 30.0) -> None:
        self.q = q
        self.vars = {"L": 28.0, "y0": 10.0}
        self.solves = 0

    def set_variables(self, values: Mapping[str, float]) -> None:
        self.vars.update(values)

    def solve(self) -> PortResponse:
        self.solves += 1
        fr = 2.4 * 30.0 / self.vars["L"]
        r = 200.0 * (1 - self.vars["y0"] / 15.0) ** 2
        f = np.linspace(1.8, 3.2, 701)
        z = r / (1 + 1j * self.q * (f / fr - fr / f))
        return PortResponse.from_zin(f, z)


def test_project_tuner_scales_frequency_then_matches_with_shape() -> None:
    fake = FakePatch()
    tuner = ProjectTuner(2.4, (TunedVar("L", 20, 40, frequency=True), TunedVar("y0", 2, 14)), max_iter=20)
    res = tuner.run(fake, {"L": 28.0, "y0": 10.0})
    assert res.success, res.message
    assert res.values["L"] == pytest.approx(30.0, rel=0.01)
    assert res.response.s11_at(2.4) <= -10
    assert res.solves <= 20
    assert "target met" in res.message


def test_project_tuner_respects_ranges_and_reports_best_effort() -> None:
    fake = FakePatch()
    tuner = ProjectTuner(2.4, (TunedVar("L", 26, 29, frequency=True), TunedVar("y0", 9, 11)), max_iter=10)
    res = tuner.run(fake, {"L": 28.0, "y0": 10.0})
    assert not res.success
    assert 26 <= res.values["L"] <= 29 and 9 <= res.values["y0"] <= 11
    assert res.values["L"] == pytest.approx(29.0)  # pushed to the edge toward 30
    assert "target not met" in res.message
    assert fake.solves <= 11  # the budget, plus the final solve of the best state


def test_project_tuner_steers_the_lower_band_edge() -> None:
    fake = FakePatch(q=3.0)
    fake.vars = {"L": 27.0, "y0": 7.5}
    tuner = ProjectTuner(2.4, (TunedVar("L", 20, 40, frequency=True),), band=(2.2, 2.6), max_iter=10)
    res = tuner.run(fake, {"L": 27.0})
    assert res.success, res.message
    assert "of 2.2-2.6 GHz" in res.message


def test_project_tuner_needs_a_first_solve() -> None:
    class Broken(FakePatch):
        def solve(self) -> PortResponse:
            raise SolverError("no licence")

    with pytest.raises(SolverError):
        ProjectTuner(2.4, (TunedVar("L", 20, 40, frequency=True),)).run(Broken(), {"L": 28.0})


# ------------------------------------------------------------------ the solver and the run's inputs
class FakeData:
    primary_sweep = "Freq"
    units_sweeps: ClassVar[dict[str, str]] = {"Freq": "GHz"}

    def get_expression_data(self, expr: str) -> tuple[list[float], list[float]]:
        return [2.3, 2.4, 2.5], [-3.0, -12.0, -3.0] if expr.startswith("dB") else [50.0, 50.0, 50.0]


class FakePost:
    def __init__(self, ok: str) -> None:
        self.ok = ok
        self.asked: list[str] = []

    def get_solution_data(self, expressions: list[str], setup_sweep_name: str) -> Any:
        self.asked.append(expressions[0])
        return FakeData() if f"({self.ok},{self.ok})" in expressions[0] else None


class FakeProjectHfss:
    def __init__(self, ok: str) -> None:
        self.excitations = ["WG:1"]
        self.post = FakePost(ok)


def test_project_solver_finds_the_port_and_remembers_it() -> None:
    hfss = FakeProjectHfss("WG:1")
    solver = ProjectSolver(hfss, "Setup1", "StudioSweep", "", {"L": "mm"})
    assert solver.port_candidates()[:3] == ["WG:1", "WG", "WG:1:1"]
    r = solver.read()
    assert r is not None and r.s11_at(2.4) == pytest.approx(-12.0)
    assert solver.port == "WG:1"
    n = len(hfss.post.asked)
    solver.read()
    assert len(hfss.post.asked) == n + 1  # no second search
    assert solver.unit("L") == "mm" and solver.unit("other") == ""


def test_project_solver_explains_a_missing_port() -> None:
    solver = ProjectSolver(FakeProjectHfss("none"), "Setup1", "StudioSweep", "P9", {})
    with pytest.raises(SolverError, match="--port"):
        solver.read()


def test_default_ranges_are_thirty_percent_and_include_the_start() -> None:
    q = ProjectRequest(Path("x.aedt"), 2.4, (TunedVarSpec("L", True), TunedVarSpec("y0", False, 12.0, 14.0)))
    a, b = _project_ranges(q, {"L": 28.0, "y0": 10.0})
    assert (a.lo, a.hi, a.frequency) == (pytest.approx(19.6), pytest.approx(36.4), True)
    assert (b.lo, b.hi, b.frequency) == (10.0, 14.0, False)  # widened to hold the start value


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        ((TunedVarSpec("nope"),), "no variable 'nope'"),
        ((TunedVarSpec("Wg"),), "expression"),
        ((), "at least one variable"),
    ],
)
def test_run_project_checks_inputs_before_starting_hfss(aedt: Path, spec: Any, match: str) -> None:
    from antenna_studio.config.settings import load_settings

    with pytest.raises(DesignInputError, match=match):
        run_project(ProjectRequest(aedt, 2.4, spec), load_settings(None))


def test_run_project_rejects_other_files_and_designs(aedt: Path, tmp_path: Path) -> None:
    from antenna_studio.config.settings import load_settings

    other = tmp_path / "model.txt"
    other.write_text("x", encoding="utf-8")
    with pytest.raises(DesignInputError, match=r"\.aedt"):
        run_project(ProjectRequest(other, 2.4, (TunedVarSpec("L"),)), load_settings(None))
    with pytest.raises(DesignInputError, match="its designs: Patch, Horn"):
        run_project(ProjectRequest(aedt, 2.4, (TunedVarSpec("L"),), design="Dipole"), load_settings(None))


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("L:freq", TunedVarSpec("L", True)),
        ("y0", TunedVarSpec("y0", False)),
        ("y0:shape=2:14", TunedVarSpec("y0", False, 2.0, 14.0)),
        ("L:frequency=20:40", TunedVarSpec("L", True, 20.0, 40.0)),
    ],
)
def test_parse_var(text: str, want: TunedVarSpec) -> None:
    assert _parse_var(text) == want


@pytest.mark.parametrize("text", ["", ":freq", "L:size", "L=40:20", "L=a:b", "L=20"])
def test_parse_var_rejects_bad_specs(text: str) -> None:
    with pytest.raises(ValueError, match="--var"):
        _parse_var(text)


def test_cli_list_shows_the_project(aedt: Path) -> None:
    out = CliRunner().invoke(app, ["tune-project", str(aedt), "--list"])
    assert out.exit_code == 0, out.output
    assert "design Patch" in out.output and "y0" in out.output and "ports: WG" in out.output


def test_cli_needs_f0_unless_listing(aedt: Path) -> None:
    out = CliRunner().invoke(app, ["tune-project", str(aedt), "--var", "L:freq"])
    assert out.exit_code == 1
    assert "--f0 is required" in out.output


def test_a_stop_request_cancels_before_the_next_solve() -> None:
    fake = FakePatch()
    flag = {"stop": False}
    solver = _stoppable(fake, lambda: flag["stop"])
    tuner = ProjectTuner(2.4, (TunedVar("L", 20, 40, frequency=True),), max_iter=20)
    solver.solve()
    flag["stop"] = True
    with pytest.raises(RunCancelledError):
        tuner.run(solver, {"L": 28.0})
    assert fake.solves == 1
    solver.set_variables({"L": 30.0})  # everything else passes through
    assert fake.vars["L"] == 30.0
    assert _stoppable(fake, None) is fake
