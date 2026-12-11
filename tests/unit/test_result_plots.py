"""Result plots added to the HFSS project after a run."""

from __future__ import annotations

import dataclasses
import logging
from typing import Any

import pytest
from fakes import FakeHfss

from antenna_studio import registry
from antenna_studio.solver.aedt import reports


def _patch() -> Any:
    return registry.get("patch").model(f0=2.4, substrate="FR4", h=1.6)


def _reports(hfss: FakeHfss) -> dict[str, dict[str, Any]]:
    return {kw["plot_name"]: kw for name, _, kw in hfss.calls if name == "create_report"}


def test_standard_plots_for_a_one_port_antenna() -> None:
    hfss, model = FakeHfss(), _patch()
    made = reports.add_result_plots(hfss, model)
    p = model.ports[0].name
    assert made == [reports.S11, reports.IMPEDANCE, reports.SMITH, reports.VSWR, reports.PATTERN, reports.GAIN_3D]
    r = _reports(hfss)
    assert r[reports.S11]["expressions"] == [f"dB(S({p},{p}))"]
    assert r[reports.S11]["setup_sweep_name"] == "Setup1 : Sweep1"
    assert r[reports.SMITH]["plot_type"] == "Smith Chart"
    pattern = r[reports.PATTERN]
    assert pattern["plot_type"] == "Radiation Pattern"
    assert pattern["setup_sweep_name"] == "Setup1 : LastAdaptive"
    assert pattern["variations"]["Phi"] == ["0deg", "90deg"]
    assert pattern["variations"]["Freq"] == [f"{model.plan.f_adapt_ghz:.12g}GHz"]
    assert r[reports.GAIN_3D]["plot_type"] == "3D Polar Plot"


def test_pattern_uses_full_circle_cuts() -> None:
    hfss, model = FakeHfss(), _patch()
    reports.add_result_plots(hfss, model)
    sphere = next(kw for name, _, kw in hfss.calls if name == "insert_infinite_sphere")
    assert (sphere["theta_start"], sphere["theta_stop"], sphere["name"]) == (-180, 180, reports.CUTS)
    assert _reports(hfss)[reports.PATTERN]["context"] == reports.CUTS
    assert _reports(hfss)[reports.GAIN_3D]["context"] == reports.SPHERE


def test_pattern_falls_back_to_the_main_sphere() -> None:
    hfss, model = FakeHfss(fail="insert_infinite_sphere"), _patch()
    reports.add_result_plots(hfss, model)
    assert _reports(hfss)[reports.PATTERN]["context"] == reports.SPHERE


def test_no_far_field_plots_without_a_far_field() -> None:
    hfss, model = FakeHfss(), _patch()
    model = dataclasses.replace(model, plan=dataclasses.replace(model.plan, far_field=False))
    made = reports.add_result_plots(hfss, model)
    assert reports.PATTERN not in made and reports.GAIN_3D not in made and reports.GAIN_FREQ not in made


def test_gain_over_frequency_when_the_sweep_keeps_fields() -> None:
    hfss, model = FakeHfss(), _patch()
    model = dataclasses.replace(model, plan=dataclasses.replace(model.plan, sweep_fields=True))
    assert reports.GAIN_FREQ in reports.add_result_plots(hfss, model)
    assert _reports(hfss)[reports.GAIN_FREQ]["variations"]["Theta"] == ["0deg"]


def test_tuning_history_plot_sweeps_every_tuned_variable() -> None:
    hfss, model = FakeHfss(), _patch()
    made = reports.add_result_plots(hfss, model, tuned=["L", "inset"])
    assert made[-1] == reports.TUNING
    assert _reports(hfss)[reports.TUNING]["variations"] == {"Freq": ["All"], "L": ["All"], "inset": ["All"]}


def test_a_failing_plot_is_skipped_not_fatal(caplog: pytest.LogCaptureFixture) -> None:
    hfss, model = FakeHfss(fail="create_report"), _patch()
    with caplog.at_level(logging.WARNING):
        assert reports.add_result_plots(hfss, model) == []
    assert "could not add the S11 plot" in caplog.text


def test_an_exception_in_a_plot_is_skipped(caplog: pytest.LogCaptureFixture) -> None:
    hfss, model = FakeHfss(), _patch()

    def boom(**kwargs: Any) -> Any:
        if kwargs["plot_name"] == reports.SMITH:
            raise RuntimeError("no smith today")
        return True

    hfss.post.create_report = boom
    with caplog.at_level(logging.WARNING):
        made = reports.add_result_plots(hfss, model)
    assert reports.SMITH not in made and reports.VSWR in made
    assert "no smith today" in caplog.text
