"""Report data and formatting without HFSS: a tune-project report, helpers, and old run folders."""

from __future__ import annotations

import json
from html import unescape
from pathlib import Path

import numpy as np
import pytest

from antenna_studio.core.results import PortResponse
from antenna_studio.reporting import write_report
from antenna_studio.reporting.data import duration, load, typo, vswr
from antenna_studio.tuning.checks import Check, at_least, at_most, freq_check, ohms
from antenna_studio.tuning.resonance import Iteration, TuneResult
from antenna_studio.workflows import (
    ProjectRequest,
    ProjectRunResult,
    RunContext,
    TunedVarSpec,
    project_command_line,
    save_response_csv,
)


def _response() -> PortResponse:
    f = np.linspace(2.0, 3.0, 201)
    z = 50 / (1 + 1j * 20 * (f / 2.6 - 2.6 / f))
    return PortResponse.from_zin(f, z)


def test_project_report_uses_the_project_layout(tmp_path: Path) -> None:
    q = ProjectRequest(
        Path("C:/designs/my antenna.aedt"), 2.6, (TunedVarSpec("patch_L", True), TunedVarSpec("inset_y")),
        design="Patch", target_db=-12.0,
    )  # fmt: skip
    ctx = RunContext.named(tmp_path, "my_antenna_tuned")
    r = _response()
    it = Iteration(1, {"patch_L": 26.5, "inset_y": 9.3}, 2.6, -14.0, 50 + 0j, 2.6, -14.0, metric=0.0)
    tune = TuneResult(True, {"patch_L": 26.5, "inset_y": 9.3}, r, [it], "target met after 1 solve(s)")
    tune.checks = [freq_check("S11 dip", 2.6, 2.6, 0.01), at_most("S11 at 2.6 GHz", -14.0, -12.0)]
    res = ProjectRunResult(q, ctx, design="Patch", setup="Setup1", port="1", units={"patch_L": "mm", "inset_y": "mm"},
                           start={"patch_L": 28.8, "inset_y": 10.6}, response=r, tune=tune)  # fmt: skip
    res.roles = {"patch_L": "frequency", "inset_y": "shape"}
    res.ranges = {"patch_L": (20.2, 37.4), "inset_y": (7.4, 13.8)}
    res.command = project_command_line(q)
    save_response_csv(r, ctx.out_dir / "s11.csv")
    (ctx.out_dir / "result.json").write_text(json.dumps(res.summary(), ensure_ascii=False), encoding="utf-8")
    files = write_report(ctx.out_dir)
    html = unescape((ctx.out_dir / "report.html").read_text(encoding="utf-8")).replace("\u00a0", " ")
    assert files[0].name == "report.html"
    assert "my antenna (Patch), 2.6 GHz" in html
    assert "Source project" in html and "my antenna.aedt" in html
    assert "frequency variable, tuned within 20.2–37.4" in html
    assert "geometry.png" not in html  # the design is the user's: no drawing
    assert "the source project" in html  # its own assumptions
    assert f'antenna-studio tune-project "{Path("C:/designs/my antenna.aedt")}" --f0 2.6GHz' in html
    assert "--var patch_L:freq --var inset_y" in html and "--design Patch --target-db -12" in html
    assert html.count(">PASS<") == 2


def test_formatting_helpers() -> None:
    assert duration(42.4) == "42 s" and duration(302) == "5 min 02 s" and duration(3725) == "1 h 02 min"
    assert vswr(-10) == pytest.approx(1.925, abs=1e-3) and vswr(0) == float("inf")
    assert ohms(48.2 - 3.14j) == "48.2 − j3.1 Ω"
    assert typo("S11 -16.5 dB on a 50 ohm line, 5.37-6.24 GHz") == "S11 −16.5 dB on a 50 Ω line, 5.37-6.24 GHz"
    assert at_least("Coverage", None, 90, "%") == Check("Coverage", "≥ 90 %", "not measured", None)
    assert freq_check("Resonance", 2.39, 2.4, 0.007).achieved == "2.3900 GHz (−0.42 %)"


def test_an_old_run_folder_without_the_new_fields_still_reports(tmp_path: Path) -> None:
    old = {
        "antenna": "patch", "f0_ghz": 2.4, "elapsed_s": 60.0, "project": str(tmp_path / "p.aedt"),
        "substrate": {"name": "FR4", "er": 4.4, "tand": 0.02, "h_mm": 1.6}, "params": {},
        "result": {"f_res_ghz": 2.41, "s11_min_db": -20.0, "s11_at_f0_db": -15.0, "band_10db_ghz": None,
                   "zin_at_res_ohm": [45.0, 2.0]},
    }  # fmt: skip
    (tmp_path / "result.json").write_text(json.dumps(old), encoding="utf-8")
    rep, _, resp = load(tmp_path)
    assert resp is None and rep.status == "not_tuned" and rep.title == "patch, 2.4 GHz"
    assert any("not reached" in r[1] for r in rep.key_figures.rows)


def test_band_text_never_reports_a_sweep_end_as_a_band_edge() -> None:
    from antenna_studio.reporting.data import _band_text

    sweep = (8.5, 11.5)
    assert _band_text([8.5, 11.5], 10, sweep).startswith("the whole sweep")
    assert _band_text([9.1, 11.5], 10, sweep) == "from 9.1000 GHz to beyond the sweep end (11.5 GHz)"
    assert _band_text([8.5, 9.9], 10, sweep) == "below the sweep start (8.5 GHz) up to 9.9000 GHz"
    assert _band_text([9.5, 10.5], 10, sweep) == "9.5000–10.5000 GHz (1000 MHz, 10.0 %)"
    assert _band_text(None, 10, sweep) == "not reached in the sweep"


def test_a_wave_port_report_leaves_out_the_impedance(tmp_path: Path) -> None:
    data = {
        "kind": "antenna", "mode": "solve", "antenna": "horn", "label": "Horn", "f0_ghz": 10.0, "elapsed_s": 51.0,
        "project": str(tmp_path / "h.aedt"), "substrate": None, "params": {},
        "plan": {"f_adapt_ghz": 10.0, "sweep_ghz": [8.5, 11.5], "sweep_points": 61, "sweep_type": "Fast",
                 "max_passes": 10, "max_delta_s": 0.02, "wave_port": True},
        "result": {"f_res_ghz": 8.86, "s11_min_db": -32.4, "s11_at_f0_db": -18.4, "band_10db_ghz": [8.5, 11.5],
                   "zin_at_res_ohm": [264.3, -64.7], "zin_at_f0_ohm": [264.3, -64.7], "peak_gain_dbi": 16.43},
    }  # fmt: skip
    (tmp_path / "result.json").write_text(json.dumps(data), encoding="utf-8")
    save_response_csv(_response(), tmp_path / "s11.csv")
    write_report(tmp_path)
    html = unescape((tmp_path / "report.html").read_text(encoding="utf-8")).replace("\u00a0", " ")
    assert "Input impedance" not in html and not (tmp_path / "figures" / "impedance.png").exists()
    assert "S11 is referenced to the mode impedance of the wave port." in html
    assert "Peak gain 16.43 dBi." in html and "16.43 dBi at 10 GHz" in html
