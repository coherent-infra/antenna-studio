"""Rendering, solving and full runs against a fake HFSS that records what it is asked to do."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fakes import FakeData, FakeHfss

from antenna_studio import registry, verification, workflows
from antenna_studio.config.settings import load_settings
from antenna_studio.core.errors import DesignInputError, SolverError
from antenna_studio.solver.aedt import backend as backend_mod
from antenna_studio.solver.aedt import compat, discovery, session
from antenna_studio.solver.aedt.backend import AedtSolver
from antenna_studio.solver.aedt.render import check_tunable, render


def _patch_model() -> Any:
    return registry.get("patch").model(f0=2.4, substrate="FR4", h=1.6)


# ------------------------------------------------------------------ render
def test_render_draws_the_whole_patch() -> None:
    model = _patch_model()
    h = FakeHfss()
    render(h, model)
    assert h.modeler.model_units == "mm"
    assert set(h.vars) == {v.name for v in model.variables}
    assert h.vars["sub_h"] == "1.6mm"
    names = h.names()
    for expected in (
        "add_material",
        "create_box",
        "create_rectangle",
        "create_polyline",
        "assign_perfecte_to_sheets",
        "lumped_port",
        "create_air_region",
        "assign_radiation_boundary_to_objects",
        "insert_infinite_sphere",
        "create_setup",
        "create_linear_count_sweep",
    ):
        assert expected in names, expected
    pec = next(c for c in h.calls if c[0] == "assign_perfecte_to_sheets")
    assert sorted(pec[1][0]) == ["Ground", "Patch"]  # the port sheet must not be PEC
    port = next(c for c in h.calls if c[0] == "lumped_port")
    line = port[2]["integration_line"]
    assert line[0][2] == 0 and line[1][2] == pytest.approx(1.6)  # ground to strip, numeric
    assert line[0][1] == pytest.approx(-model.values()["feed_len"])
    box = next(c for c in h.calls if c[0] == "create_box")
    assert "patch_W" in box[1][1][0]  # the substrate follows the patch width
    setup = next(c for c in h.calls if c[0] == "create_setup")
    assert setup[2]["Frequency"] == "2.4GHz"
    sweep = next(c for c in h.calls if c[0] == "create_linear_count_sweep")
    assert sweep[1][2:5] == (pytest.approx(1.68), pytest.approx(3.12), 131)


@pytest.mark.parametrize("method", ["create_box", "create_polyline", "lumped_port", "create_setup"])
def test_render_reports_hfss_failures(method: str) -> None:
    with pytest.raises(SolverError):
        render(FakeHfss(fail=method), _patch_model())


def test_tuned_variables_must_not_move_ports() -> None:
    model = _patch_model()
    check_tunable(model, ["patch_L", "inset_y"])
    with pytest.raises(DesignInputError, match="feed_len"):
        check_tunable(model, ["feed_len"])


# ------------------------------------------------------------------ backend
def _data(unit: str = "GHz", scale: float = 1.0) -> FakeData:
    f = np.linspace(2.0, 2.8, 81)
    z = 50 / (1 + 1j * 30 * (f / 2.4 - 2.4 / f))
    s = 20 * np.log10(np.abs((z - 50) / (z + 50)) + 1e-12)
    return FakeData(f * scale, unit, s, z)


def test_solver_reads_s11_impedance_and_unit() -> None:
    h = FakeHfss(data=[_data("MHz", 1000.0)])
    solver = AedtSolver(h, _patch_model())
    solver.set_variables({"patch_L": 28.5})
    assert h.vars["patch_L"] == "28.5mm"
    r = solver.solve()
    assert r.f_res_ghz == pytest.approx(2.4, abs=0.005)
    assert r.zin_at(2.4) == pytest.approx(50, abs=1)
    assert "save_project" in h.names()
    assert solver.solves == 1


def test_solver_retries_once_when_hfss_returns_no_data(caplog: pytest.LogCaptureFixture) -> None:
    h = FakeHfss(data=[None, _data()])
    solver = AedtSolver(h, _patch_model())
    with caplog.at_level(logging.WARNING):
        solver.solve()
    assert solver.solves == 2
    assert "solving once more" in caplog.text


def test_solver_errors_are_explained() -> None:
    with pytest.raises(SolverError, match="Message Manager"):
        AedtSolver(FakeHfss(fail="analyze_setup"), _patch_model()).solve()
    with pytest.raises(SolverError, match="no S11 data"):
        AedtSolver(FakeHfss(data=[None, None]), _patch_model()).solve()
    with pytest.raises(DesignInputError):
        AedtSolver(FakeHfss(), _patch_model()).set_variables({"nope": 1.0})


def test_backend_module_exposes_solver() -> None:
    assert backend_mod.AedtSolver is AedtSolver


# ------------------------------------------------------------------ full run
class FakePatchHfss(FakeHfss):
    """Behaves like a patch: resonance follows patch_L, resistance follows the inset."""

    def analyze_setup(self, *a: Any, **k: Any) -> bool:
        self.calls.append(("analyze_setup", a, k))
        L = float(self.vars["patch_L"].removesuffix("mm"))
        y = float(self.vars["inset_y"].removesuffix("mm"))
        f = np.linspace(1.68, 3.12, 131)
        fr = 2.4 * 28.4 / L
        z = 280 * np.cos(np.pi * y / L) ** 2 / (1 + 1j * 35 * (f / fr - fr / f))
        s = 20 * np.log10(np.abs((z - 50) / (z + 50)) + 1e-12)
        self.data.append(FakeData(f, "GHz", s, z))
        return True


@pytest.fixture
def fake_aedt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    state: dict[str, Any] = {}
    install = discovery.AedtInstall("2025.2", tmp_path, True, "test")
    monkeypatch.setattr(compat, "require_backend", lambda: compat.Backend(compat.MODERN, "1.11", "x"))
    monkeypatch.setattr(discovery, "find_installs", lambda **k: [install])
    monkeypatch.setattr("antenna_studio.workflows.check_disk_space", lambda *a: [])

    class FakeSession:
        def __init__(self, inst: Any, options: Any, backend: Any = None) -> None:
            state["options"] = options
            self.hfss = FakePatchHfss()
            state["hfss"] = self.hfss

        def open(self, project: Path, design: str) -> Any:
            state["project"], state["cwd"] = project, Path.cwd()
            return self.hfss

        def save(self) -> None:
            self.hfss.calls.append(("session.save", (), {}))

        def __enter__(self) -> Any:
            return self

        def __exit__(self, *exc: object) -> None:
            state["released"] = True

    monkeypatch.setattr(session, "AedtSession", FakeSession)
    return state


def test_tune_run_end_to_end(fake_aedt: dict[str, Any], tmp_path: Path) -> None:
    settings = load_settings(None, projects={"dir": tmp_path / "projects"}, aedt={"non_graphical": True})
    req = registry.get("patch").request(f0=2.4, substrate="FR4", h=1.6)
    before = Path.cwd()
    res = workflows.run(req, settings, mode="tune")
    assert Path.cwd() == before
    assert fake_aedt["cwd"] == res.ctx.out_dir  # AEDT runs from the run folder (its batch.log lands there)
    assert fake_aedt["released"]
    assert fake_aedt["options"].non_graphical
    assert res.tune is not None and res.tune.success, res.tune.message if res.tune else None
    summary = json.loads((res.ctx.out_dir / "result.json").read_text(encoding="utf-8"))
    assert summary["tuning"]["success"] is True
    assert summary["result"]["f_res_ghz"] == pytest.approx(2.4, rel=0.007)
    assert (res.ctx.out_dir / "s11.png").stat().st_size > 1000
    log = (res.ctx.out_dir / "run.log").read_text(encoding="utf-8")
    assert "solve 1" in log and "run finished" in log
    assert fake_aedt["project"] == res.ctx.project_path
    names = fake_aedt["hfss"].names()
    plots = [k["plot_name"] for n, _, k in fake_aedt["hfss"].calls if n == "create_report"]
    assert plots[0] == "S11" and plots[-1] == "S11 every tuning step"
    assert names[-1] == "session.save"  # the plots are saved, also when AEDT stays open
    assert not logging.getLogger("antenna_studio").handlers or all(
        not isinstance(h, logging.FileHandler) for h in logging.getLogger("antenna_studio").handlers
    )


def test_build_run_draws_without_solving(fake_aedt: dict[str, Any], tmp_path: Path) -> None:
    settings = load_settings(None, projects={"dir": tmp_path})
    req = registry.get("patch").request(f0=5.8, substrate="RO4003C", h=0.813)
    res = workflows.run(req, settings, mode="build", graphical=True)
    assert res.response is None and res.tune is None
    assert "analyze_setup" not in fake_aedt["hfss"].names()
    assert fake_aedt["options"].non_graphical is False
    plots = [k["plot_name"] for n, _, k in fake_aedt["hfss"].calls if n == "create_report"]
    assert "S11" in plots and "S11 every tuning step" not in plots  # they fill in once solved in HFSS
    assert json.loads((res.ctx.out_dir / "result.json").read_text(encoding="utf-8"))["antenna"] == "patch"


def test_run_refuses_unbuildable_antenna_and_bad_mode(
    fake_aedt: dict[str, Any], tmp_path: Path, sketch_antenna: object
) -> None:
    from antenna_studio.core.errors import NotAvailableYetError

    settings = load_settings(None, projects={"dir": tmp_path})
    with pytest.raises(NotAvailableYetError):
        workflows.run(registry.get("sketch").request(f0=2.4), settings)
    with pytest.raises(ValueError, match="mode"):
        workflows.run(registry.get("patch").request(f0=2.4, substrate="FR4", h=1.6), settings, mode="x")


def test_run_folders_are_unique(tmp_path: Path) -> None:
    req = registry.get("patch").request(f0=2.45, substrate="FR4", h=1.6)
    a = workflows.RunContext.create(tmp_path, req)
    b = workflows.RunContext.create(tmp_path, req)
    assert a.out_dir != b.out_dir
    assert a.name.startswith("patch_2p45GHz_")


# ------------------------------------------------------------------ CLI
def test_cli_tune_and_list(fake_aedt: dict[str, Any], tmp_path: Path, sketch_antenna: object) -> None:
    from typer.testing import CliRunner

    from antenna_studio.cli.main import app

    runner = CliRunner()
    out = runner.invoke(
        app, ["tune", "patch", "--f0", "2.4GHz", "--substrate", "FR4", "--h", "1.6mm", "--out", str(tmp_path), "--json"]
    )
    assert out.exit_code == 0, out.output
    summary = json.loads(out.output)
    assert summary["tuning"]["success"] is True
    assert Path(summary["project"]).parent.parent == tmp_path

    text = runner.invoke(
        app, ["tune", "patch", "--f0", "2.4GHz", "--substrate", "FR4", "--h", "1.6mm", "--out", str(tmp_path)]
    )
    assert text.exit_code == 0, text.output
    assert "targets met" in text.output and "patch_L" in text.output

    bad = runner.invoke(app, ["tune", "sketch", "--f0", "2.4GHz", "--out", str(tmp_path)])
    assert bad.exit_code == 1 and "not available yet" in bad.output

    listing = runner.invoke(app, ["list"])
    assert "HFSS" in listing.output
    rows = {line.split()[0]: line.split() for line in listing.output.splitlines()[2:] if line.strip()}
    assert "verified" in rows["patch"]
    assert "verified" in rows["vivaldi"]
    assert "verified" not in rows["sketch"] and "unverified" not in rows["sketch"]


def test_solver_error_quotes_aedt_errors(tmp_path: Path) -> None:
    log = tmp_path / "batch.log"
    log.write_text("[error] an old failure from an earlier solve\n", encoding="utf-8")

    class Failing(FakeHfss):
        def analyze_setup(self, *a: Any, **k: Any) -> bool:
            with log.open("a", encoding="utf-8") as f:
                f.write(
                    "[info] meshing\n[error] Definition Mesh, process mesh3d : Unexpected internal software error.\n"
                )
            return False

    with pytest.raises(SolverError) as e:
        AedtSolver(Failing(), _patch_model(), batch_log=log).solve()
    text = str(e.value)
    assert "mesh3d" in text
    assert "old failure" not in text  # only what this solve wrote


def test_cli_json_output_stays_clean_when_pyaedt_prints(
    fake_aedt: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from antenna_studio.cli.main import app

    real_run = workflows.run

    def noisy_run(*a: Any, **k: Any) -> Any:
        print("PyAEDT INFO: chatter on stdout")
        return real_run(*a, **k)

    monkeypatch.setattr(workflows, "run", noisy_run)
    out = CliRunner().invoke(
        app,
        ["solve", "patch", "--f0", "2.4GHz", "--substrate", "FR4", "--h", "1.6mm", "--out", str(tmp_path), "--json"],
    )
    assert out.exit_code == 0, out.output
    assert json.loads(out.stdout)["antenna"] == "patch"


def test_student_mesh_limit_is_explained(tmp_path: Path) -> None:
    log = tmp_path / "batch.log"
    log.write_text("", encoding="utf-8")

    class Failing(FakeHfss):
        def analyze_setup(self, *a: Any, **k: Any) -> bool:
            log.write_text(
                "[error] Setup1: Mesh size (66393 volume elements) is greater than the limit for simulation "
                "in Ansys Electronics Desktop Student.\n",
                encoding="utf-8",
            )
            return False

    with pytest.raises(SolverError, match="Student licence allows"):
        AedtSolver(Failing(), _patch_model(), batch_log=log).solve()


def test_runs_report_their_verification(
    fake_aedt: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = load_settings(None, projects={"dir": tmp_path})
    res = workflows.run(registry.get("patch").request(f0=2.4, substrate="FR4", h=1.6), settings, mode="build")
    summary = json.loads((res.ctx.out_dir / "result.json").read_text(encoding="utf-8"))
    assert summary["verification"]["status"] == "verified"
    assert "not been verified" not in (res.ctx.out_dir / "run.log").read_text(encoding="utf-8")

    monkeypatch.delitem(verification.RECORDS, "vivaldi")  # every type is verified: pretend one is not
    req = registry.get("vivaldi").request(f0=2.4, substrate="FR4", h=1.6)
    res = workflows.run(req, settings, mode="build")
    summary = json.loads((res.ctx.out_dir / "result.json").read_text(encoding="utf-8"))
    assert summary["verification"] == {
        "variant": "vivaldi",
        "status": "unverified",
        "detail": verification.lookup("vivaldi").detail,
    }
    log = (res.ctx.out_dir / "run.log").read_text(encoding="utf-8")
    assert "vivaldi has not been verified in a real HFSS solve yet" in log


# ------------------------------------------------------------------ design reports
SECTIONS = ["Summary", "Design inputs", "Geometry", "Performance", "Tuning record", "Verification and limits",
            "Run record"]  # fmt: skip


def test_tune_run_writes_a_complete_report(fake_aedt: dict[str, Any], tmp_path: Path) -> None:
    settings = load_settings(None, projects={"dir": tmp_path})
    res = workflows.run(registry.get("patch").request(f0=2.4, substrate="FR4", h=1.6), settings, mode="tune")
    out = res.ctx.out_dir
    html = (out / "report.html").read_text(encoding="utf-8")
    md = (out / "report.md").read_text(encoding="utf-8")
    for n, name in enumerate(SECTIONS, 1):
        assert f'<span class="n">{n}</span>{name}</h2>' in html
        assert f"## {n} {name}" in md
    assert "Targets met" in html and "HFSS-verified variant" in html
    assert html.count("data:image/png;base64,") == 4  # geometry, S11, impedance, tuning
    assert "Figure 4. Tuning progress" in html and "](figures/tuning.png)" in md
    for f in ("geometry", "s11", "impedance", "tuning"):
        assert (out / "figures" / f"{f}.png").stat().st_size > 5000
    summary = json.loads((out / "result.json").read_text(encoding="utf-8"))
    checks = summary["tuning"]["checks"]
    assert [c["name"] for c in checks] == ["Resonance", "S11 at resonance"] and all(c["passed"] for c in checks)
    assert html.count(">PASS<") == 2 and ">FAIL<" not in html
    assert summary["command"] == "antenna-studio tune patch --f0 2.4GHz --substrate FR4 --h 1.6mm"
    assert "Student Student" not in html and "2025 R2 Student" in html
    assert "50\u00a0Ω microstrip width" in html  # typography applied to model descriptions
    # Poppins embedded (the report works offline), no internal tags, justified text
    assert "font-family: 'Poppins'" in html and "data:font/woff2;base64," in html
    assert "docs/reports.md" not in html and "docs/reports.md" not in md
    assert "text-align: justify" in html
    # the tuned parameters lead section 5; every solve is listed, collapsed
    tuned = md.split("### Tuned parameters")[1].split("###")[0]
    assert "| patch_L | patch length (sets resonance) |" in tuned and "| inset_y |" in tuned
    assert "| sub_h |" not in tuned  # only what was tuned
    assert "<summary>All 2 solves</summary>" in html
    # a number never splits from its unit
    assert re.search(r"\d (GHz|MHz|dB|%|Ω|mm)\b", html.split("<body>")[1]) is None
    # Markdown tables have as many cells in every row as in the header
    geometry = md.split("## 3 Geometry")[1].split("## 4")[0]
    table = [ln for ln in geometry.splitlines() if ln.startswith("|")]
    assert len(table) == 2 + 7 and all(ln.endswith("|") for ln in table)
    assert len({ln.count("|") for ln in table}) == 1
    # the csv holds the final solve
    rows = (out / "s11.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "f_ghz,s11_db,re_zin_ohm,im_zin_ohm" and len(rows) > 100


def test_solve_run_report_says_not_tuned_and_report_command_rewrites_it(
    fake_aedt: dict[str, Any], tmp_path: Path
) -> None:
    from typer.testing import CliRunner

    from antenna_studio.cli.main import app

    settings = load_settings(None, projects={"dir": tmp_path})
    res = workflows.run(registry.get("patch").request(f0=2.4, substrate="FR4", h=1.6), settings, mode="solve")
    out = res.ctx.out_dir
    html = (out / "report.html").read_text(encoding="utf-8")
    assert "Not tuned" in html and "No requirements: this run was not tuned." in html
    assert "Solved once at the synthesized dimensions" in html
    (out / "report.html").unlink()
    ok = CliRunner().invoke(app, ["report", str(out)])
    assert ok.exit_code == 0, ok.output
    assert (out / "report.html").read_text(encoding="utf-8") == html
    bad = CliRunner().invoke(app, ["report", str(tmp_path)])
    assert bad.exit_code == 1 and "not a run folder" in bad.output


def test_custom_specification_tunes_and_reports(fake_aedt: dict[str, Any], tmp_path: Path) -> None:
    from importlib.resources import files

    text = (files("antenna_studio.custom") / "examples" / "inset_patch.json").read_text(encoding="utf-8")
    text = re.sub(r"\bpl\b", "patch_L", re.sub(r"\biy\b", "inset_y", text))  # the names the fake responds to
    spec = json.loads(text)
    spec["f0"] = 2.4
    path = tmp_path / "my patch.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    settings = load_settings(None, projects={"dir": tmp_path / "runs"})
    res = workflows.run_custom(path, settings, mode="tune")
    out = res.ctx.out_dir
    assert res.tune is not None and res.tune.success, res.tune.message
    assert out.name.startswith("2_45_ghz_inset_fed_patch_2p4GHz_")
    assert json.loads((out / "spec.json").read_text(encoding="utf-8")) == spec  # repeatable from its folder
    hfss = fake_aedt["hfss"]
    assert hfss.vars["sw"] == "pw + 24 * unit_mm" and hfss.vars["unit_mm"] == "1mm"
    summary = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert summary["kind"] == "custom" and summary["command"] == f'antenna-studio tune "{path}"'
    assert [v["name"] for v in summary["variables"]][:2] == ["h", "pw"]  # unit_mm is internal
    sw = next(v for v in summary["variables"] if v["name"] == "sw")
    assert sw["description"] == "substrate width" and not sw["tuned"]
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "| Specification | my patch.json |" in md and "| Material fr4 | εr = 4.4, tan δ = 0.02 |" in md
    assert "| Name | Description | Unit | Start | Final | Change |" in md  # not "Synthesized"
    assert "](figures/geometry.png)" in md and (out / "figures" / "geometry.png").exists()
    assert "| spec.json | the antenna specification this run was built from |" in md
