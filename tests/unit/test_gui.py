"""The desktop app, driven offscreen: forms for every antenna, the preview, background runs, history, settings.

Needs the "gui" extra; skipped without it.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox

from antenna_studio.core import registry

log = logging.getLogger("antenna_studio.test_gui")


# ------------------------------------------------------------------ job targets (run in a worker process)
def fake_run(request: Any, settings: Any, mode: str, stop: Callable[[], bool]) -> dict[str, Any]:
    for i in (1, 2):
        log.info("solve %d: resonance 2.45 GHz", i)
    return {
        "mode": mode,
        "project": str(Path(settings.projects.dir) / "patch_run" / "patch_run.aedt"),
        "result": {"f_res_ghz": 2.4502, "s11_min_db": -21.3, "band_10db_ghz": [2.41, 2.49]},
        "tuning": {"success": True, "solves": 2},
    }


def slow_run(request: Any, settings: Any, mode: str, stop: Callable[[], bool]) -> None:
    from antenna_studio.core.errors import RunCancelledError

    for i in range(400):
        if stop():
            raise RunCancelledError("cancelled before the next solve")
        log.info("solve %d", i + 1)
        time.sleep(0.05)


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def app() -> QApplication:
    from antenna_studio.gui.app import create_app

    return create_app([])


@pytest.fixture
def settings_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every page reads a private config.toml pointing at a private projects folder."""
    from antenna_studio.config import settings as settings_mod

    path = tmp_path / "config.toml"
    path.write_text(f'[projects]\ndir = "{(tmp_path / "projects").as_posix()}"\n', encoding="utf-8")
    real = settings_mod.load_settings
    monkeypatch.setattr(settings_mod, "load_settings", lambda config_file=None, **kw: real(config_file or path, **kw))
    for mod in ("design", "project", "custom", "runs", "settings"):
        monkeypatch.setattr(
            f"antenna_studio.gui.pages.{mod}.load_settings",
            lambda config_file=None, **kw: real(config_file or path, **kw),
        )
    monkeypatch.setattr("antenna_studio.gui.main_window.MainWindow._aedt_status", lambda self: "AEDT: test")
    return path


@pytest.fixture
def window(app: QApplication, settings_file: Path) -> Iterator[Any]:
    from antenna_studio.gui.main_window import MainWindow

    w = MainWindow(config_file=settings_file)
    yield w
    w.bridge.runner.grace_s = 1
    w.close()


def settle(app: QApplication, until: Callable[[], bool], timeout: float = 60.0) -> None:
    end = time.time() + timeout
    while not until():
        if time.time() > end:
            raise TimeoutError("the app did not reach the expected state")
        app.processEvents()
        time.sleep(0.02)


def pick(page: Any, key: str) -> None:
    page.antenna.setCurrentIndex(page.antenna.findData(key))


# ------------------------------------------------------------------ designer
def test_every_antenna_gets_a_form_and_a_starting_design(window: Any) -> None:
    page = window.design
    assert page.antenna.count() == len(registry.all_antennas())
    for d in registry.all_antennas():
        pick(page, d.key)
        assert len(page.params) == len(d.Params.model_fields)
        page.refresh_preview()
        assert page.error.text() == "", f"{d.key}: {page.error.text()}"
        assert page.dims.rowCount() > 0, d.key
        assert page.figure.pixmap() is not None and not page.figure.pixmap().isNull(), d.key


def test_parameter_fields_follow_their_definitions(window: Any) -> None:
    page = window.design
    pick(page, "patch_array")
    (elements,) = page.params
    assert isinstance(elements.widget, QComboBox) and [elements.widget.itemText(i) for i in (0, 1)] == ["2", "4"]
    pick(page, "horn")
    (gain,) = page.params
    assert isinstance(gain.widget, QDoubleSpinBox) and (gain.widget.minimum(), gain.widget.maximum()) == (10, 25)
    pick(page, "dipole")  # free space or printed
    assert page.substrate.itemText(0) == "None (free space)" and not page.h.isEnabled()
    pick(page, "horn")  # all metal
    assert page.sub_box.isHidden()


def test_substrate_choice_sets_the_board(window: Any) -> None:
    page = window.design
    pick(page, "patch")
    page.substrate.setCurrentText("Rogers RT/duroid 5880")
    assert page.er.value() == pytest.approx(2.2) and not page.er.isEnabled()
    page.substrate.setCurrentText("Custom")
    assert page.er.isEnabled() and page.tand.isEnabled()
    page.er.setValue(3.0)
    page.tand.setValue(0.001)
    req = page.request()
    assert req.substrate.er == 3.0 and req.substrate.tand == 0.001


def test_invalid_inputs_disable_the_runs(window: Any) -> None:
    page = window.design
    pick(page, "reconfigurable")
    page.params[0].widget.setText("2.4")  # the ON frequency must be lower than f0
    page.refresh_preview()
    assert "f0" in page.error.text() and not page.tune_btn.isEnabled()
    page.params[0].widget.setText("")
    page.refresh_preview()
    assert page.error.text() == "" and page.tune_btn.isEnabled()


def test_a_run_streams_its_log_and_shows_the_result(window: Any, app: QApplication) -> None:
    page = window.design
    page.target = fake_run
    pick(page, "patch")
    page.refresh_preview()
    page.start("tune")
    assert not page.tune_btn.isEnabled() and page.run.cancel_btn.isEnabled()
    settle(app, lambda: page.run.job is not None and page.run.job.state.done)
    settle(app, lambda: page.run.status.text() == "Targets met")
    assert "solve 2: resonance 2.45 GHz" in page.run.console.toPlainText()
    assert "S11 minimum −21.30 dB at 2.4502 GHz" in page.run.result.text() and "2 solves" in page.run.result.text()
    assert page.run.open_folder.isEnabled() and not page.run.open_report.isEnabled()  # no report in the fake folder
    assert page.tune_btn.isEnabled() and not page.run.cancel_btn.isEnabled()


def test_a_run_can_be_cancelled(window: Any, app: QApplication) -> None:
    page = window.design
    page.target = slow_run
    page.start("tune")
    settle(app, lambda: page.run.step.text().startswith("Solve"))
    page.run.cancel()
    settle(app, lambda: page.run.job is not None and page.run.job.state.done)
    settle(app, lambda: page.run.status.text() == "Cancelled")
    assert "cancelled before the next solve" in page.run.result.text()


# ------------------------------------------------------------------ runs and settings
def test_runs_lists_the_run_folders(window: Any, settings_file: Path) -> None:
    projects = settings_file.parent / "projects"
    for name, tuned, ok in (("a", True, True), ("b", True, False), ("c", False, False)):
        folder = projects / name
        folder.mkdir(parents=True)
        data: dict[str, Any] = {
            "label": f"Design {name}",
            "f0_ghz": 2.45,
            "started": "2026-12-10 10:00",
            "result": {"s11_at_f0_db": -12.5},
        }
        if tuned:
            data["tuning"] = {"success": ok}
        (folder / "result.json").write_text(json.dumps(data), encoding="utf-8")
        (folder / "report.html").write_text("<html></html>", encoding="utf-8")
    page = window.runs
    page.refresh()
    results = sorted(r.result for r in page.runs)
    assert results == ["Not tuned", "Targets met", "Targets not met"]
    assert page.table.rowCount() == 3 and page.empty.isHidden()
    assert page.runs[0].s11_f0 == "−12.50 dB"
    page.table.selectRow(0)
    assert page.report_btn.isEnabled() and page.folder_btn.isEnabled()


def test_settings_are_saved_to_config_toml(window: Any, settings_file: Path) -> None:
    from antenna_studio.config.settings import load_settings

    page = window.settings
    page.headless.setChecked(True)
    page.provider.setCurrentIndex(page.provider.findData("gemini"))
    page.model.setText("gemini-4-carbon")
    page.min_free.setValue(5.0)
    assert page.save() == settings_file
    s = load_settings(settings_file)
    assert s.aedt.non_graphical is True and s.projects.min_free_gb == 5.0
    assert s.assistant.provider == "gemini" and s.assistant.model == "gemini-4-carbon"
    assert s.projects.dir == settings_file.parent / "projects"


# ------------------------------------------------------------------ tune project
def fake_project_run(request: Any, settings: Any, stop: Callable[[], bool]) -> dict[str, Any]:
    log.info("solve 1 (start): L=28 -> dip 2.35 GHz")
    names = ",".join(f"{v.name}:{'f' if v.frequency else 's'}:{v.lo:g}-{v.hi:g}" for v in request.variables)
    log.info("request %s %s %s %s", request.design, names, request.band_ghz, request.max_solves)
    return {"mode": "tune-project", "tuning": {"success": True, "solves": 1}}


def test_tune_project_reads_the_project_and_runs(window: Any, app: QApplication, tmp_path: Path) -> None:
    from test_project_tune import AEDT_TEXT

    path = tmp_path / "my antenna.aedt"
    path.write_text(AEDT_TEXT, encoding="utf-8")
    page = window.project
    page.target = fake_project_run
    assert not page.tune_btn.isEnabled()  # nothing chosen yet
    page.load(path)
    assert [page.design.itemText(i) for i in range(page.design.count())] == ["Patch", "Horn"]
    assert "setups: Setup1" in page.contents.text() and "ports: P1" in page.contents.text()
    rows = {r.name: r for r in page.rows}
    assert set(rows) == {"L", "W", "y0", "Wg", "$sub_er"}
    assert not rows["Wg"].tune.isEnabled()  # an expression cannot be tuned
    assert rows["L"].shown == "28 mm" and rows["L"].lo.value() == pytest.approx(19.6)
    assert not page.tune_btn.isEnabled()
    rows["L"].tune.setChecked(True)
    rows["L"].role.setCurrentIndex(1)  # frequency
    rows["y0"].tune.setChecked(True)
    page.band.setChecked(True)
    page.lo.setValue(2.3)
    page.hi.setValue(2.6)
    page.max_solves.setValue(12)
    assert page.tune_btn.isEnabled()
    page.start()
    settle(app, lambda: page.run.job is not None and page.run.job.state.done)
    settle(app, lambda: page.run.status.text() == "Targets met")
    assert "request Patch L:f:19.6-36.4,y0:s:7-13 (2.3, 2.6) 12" in page.run.console.toPlainText()


def test_tune_project_reports_bad_choices(window: Any, tmp_path: Path) -> None:
    from test_project_tune import AEDT_TEXT

    path = tmp_path / "p.aedt"
    path.write_text(AEDT_TEXT, encoding="utf-8")
    page = window.project
    page.load(path)
    row = next(r for r in page.rows if r.name == "L")
    row.tune.setChecked(True)
    row.lo.setValue(40.0)  # above the maximum
    page.start()
    assert "minimum must be below the maximum" in page.error.text() and page.run.job is None


# ------------------------------------------------------------------ custom
def fake_spec_run(path: Any, settings: Any, mode: str, stop: Callable[[], bool]) -> dict[str, Any]:
    log.info("spec %s %s", Path(path).name, mode)
    return {"mode": mode, "tuning": {"success": False, "solves": 3}}


def test_custom_checks_previews_saves_and_runs(window: Any, app: QApplication, settings_file: Path) -> None:
    page = window.custom
    page.target = fake_spec_run
    assert page.valid and page.state.text() == "Specification OK"  # New starts from the worked example
    assert page.tuned.rowCount() == 2 and not page.figure.pixmap().isNull()
    text = page.editor.toPlainText()
    page.editor.setPlainText(text.replace('"min": 3', '"min": 12'))
    page.check()
    assert not page.valid and "1 problem" in page.state.text() and "min < value < max" in page.problems.text()
    assert not page.tune_btn.isEnabled()
    page.editor.setPlainText("{ not json")
    page.check()
    assert "not valid JSON" in page.problems.text()
    page.editor.setPlainText(text)
    page.start("tune")  # an unsaved spec is saved to <projects>/specs first
    saved = settings_file.parent / "projects" / "specs" / "2_45_ghz_inset_fed_patch.json"
    assert saved.exists() and page.path == saved and not page.dirty
    settle(app, lambda: page.run.job is not None and page.run.job.state.done)
    settle(app, lambda: page.run.status.text() == "Targets not met")
    assert "spec 2_45_ghz_inset_fed_patch.json tune" in page.run.console.toPlainText()


def test_custom_opens_a_file(window: Any, tmp_path: Path) -> None:
    from antenna_studio.gui.pages.custom import example_text

    path = tmp_path / "mine.json"
    path.write_text(example_text().replace("2.45 GHz inset-fed patch", "My patch"), encoding="utf-8")
    page = window.custom
    page.open(path)
    assert page.path == path and not page.dirty and page.valid and str(path) == page.file.text()
    page.editor.insertPlainText(" ")
    assert page.dirty and page.file.text().endswith("(changed)")


# ------------------------------------------------------------------ assistant
def test_assistant_converses_and_hands_a_checked_spec_to_custom(
    window: Any, app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_assistant import EXAMPLE, FakeOpenAI, broken_example, fenced

    from antenna_studio.assistant import providers
    from antenna_studio.assistant.providers import PROVIDERS, OpenAICompatibleBackend

    client = FakeOpenAI(("Which band?", "stop"), (fenced(broken_example()), "stop"), (fenced(EXAMPLE), "stop"))
    made: list[tuple[str, Any]] = []

    def fake_make(key: str, **kw: Any) -> Any:
        made.append((key, kw))
        return OpenAICompatibleBackend(client, PROVIDERS["openai"], "gpt-test")

    monkeypatch.setattr(providers, "make_backend", fake_make)
    page = window.assistant
    page.provider.setCurrentIndex(page.provider.findData("openai"))
    assert "sent to OpenAI" in page.notice.text()
    page.input.setPlainText("A patch for Wi-Fi")
    page.send()
    settle(app, lambda: not page.busy)
    assert made[0][0] == "openai" and page.messages[-1] == ("assistant", "Which band?")
    assert page.input.toPlainText() == "" and not page.open_btn.isEnabled()
    page.input.setPlainText("Write it")
    page.send()
    settle(app, lambda: not page.busy)
    notes = [t for r, t in page.messages if r == "note"]
    assert notes == ["Antenna Studio found 1 problem in the specification and sent it back to fix."]
    assert page.spec_state.text() == "Checked" and page.open_btn.isEnabled() and page.spec_vars.rowCount() == 2
    assert "Specification (" in page.view.toHtml()  # the block shows as a chip, not raw JSON
    page.open_btn.click()
    assert window.stack.currentWidget() is window.custom
    assert window.custom.valid and window.custom.path is None and window.custom.dirty


def test_assistant_shows_errors_in_the_conversation(
    window: Any, app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    from antenna_studio.assistant import providers
    from antenna_studio.core.errors import DesignInputError

    def no_key(key: str, **kw: Any) -> Any:
        raise DesignInputError("OpenAI: no API key. Set OPENAI_API_KEY.")

    monkeypatch.setattr(providers, "make_backend", no_key)
    page = window.assistant
    page.input.setPlainText("hello")
    page.send()
    assert page.status.text() == "Not sent" and page.messages[-1] == ("note", "OpenAI: no API key. Set OPENAI_API_KEY.")
    assert page.input.toPlainText() == "hello"  # kept, to send again once a key is set

    class Failing:
        provider, model, messages = "openai", "m", []

        def add_user(self, text: str) -> None: ...

        def reply(self, system: str, on_text: Any) -> Any:
            raise RuntimeError("connection reset")

    monkeypatch.setattr(providers, "make_backend", lambda key, **kw: Failing())
    page.send()
    settle(app, lambda: not page.busy)
    assert page.status.text() == "Not answered" and page.messages[-1] == ("note", "connection reset")
    assert page.send_btn.isEnabled()


# ------------------------------------------------------------------ the new-version notice
def test_update_banner_shows_a_newer_release(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from antenna_studio import updates
    from antenna_studio.gui import updates as gui_updates

    assert window.banner.isHidden()  # tests never check online (conftest)
    rel = updates.Release("9.0.0", "https://example.invalid/page", "https://example.invalid/a.msi")
    monkeypatch.delattr(sys, "frozen", raising=False)
    window.banner.show_release(rel)
    assert not window.banner.isHidden()
    assert "9.0.0 is available" in window.banner.text.text()
    assert "pip install -U" in window.banner.text.text() and window.banner.download.isHidden()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    window.banner.show_release(rel)
    assert not window.banner.download.isHidden()
    assert gui_updates.download_link(rel) == "https://example.invalid/a.msi"
    window.banner.later.click()
    assert window.banner.isHidden()


def test_settings_check_now(window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from antenna_studio import updates

    page = window.settings
    monkeypatch.setattr(updates, "latest_release", lambda timeout=6.0: None)
    page._check_now()
    assert "Could not reach GitHub" in page.update_state.text()
    monkeypatch.setattr(updates, "latest_release", lambda timeout=6.0: updates.Release("0.0.1", "p", None))
    page._check_now()
    assert "latest version" in page.update_state.text()
    monkeypatch.setattr(updates, "latest_release", lambda timeout=6.0: updates.Release("99.0", "p", None))
    page._check_now()
    assert "99.0 is available" in page.update_state.text() and not window.banner.isHidden()
    assert page.check_updates.isChecked() is False  # the tests' environment turns the start check off


# ------------------------------------------------------------------ look and placement
def test_settings_show_no_internal_details(window: Any, settings_file: Path) -> None:
    from PySide6.QtWidgets import QLabel

    texts = " ".join(lbl.text() for lbl in window.settings.findChildren(QLabel))
    assert str(settings_file) not in texts and "config.toml" not in texts  # where settings live is not shown
    assert "sends nothing" not in texts  # nor how the update check works


def test_tables_highlight_whole_rows(window: Any) -> None:
    from antenna_studio.gui.widgets import RowDelegate, Table, fill, table

    t = table(["A", "B"])
    assert isinstance(t, Table) and isinstance(t.itemDelegate(), RowDelegate)
    fill(t, [["1", "2"], ["3", "4"]])
    t.selectRow(1)
    assert [i.row() for i in t.selectionModel().selectedRows()] == [1]
    assert t.rowHeight(0) >= 40  # roomy rows


def test_window_fits_inside_the_free_screen_area(window: Any) -> None:
    from PySide6.QtCore import QRect

    window.resize(1360, 860)
    free = QRect(0, 40, 1280, 680)  # a small, scaled screen with a taskbar at the top
    window.fit_on_screen(free)
    frame = window.frameGeometry()
    assert frame.top() >= free.top() and frame.left() >= free.left()
    assert frame.height() <= free.height() and frame.width() <= free.width()


# ------------------------------------------------------------------ the guided custom form
def test_guided_form_edits_the_specification(window: Any) -> None:
    page = window.custom
    form = page.form
    assert page.guided and page.valid  # the form is the default view, showing the worked example
    assert form.name.text() == "2.45 GHz inset-fed patch" and form.vars.rowCount() == 9
    assert form.shape_list.count() == 4 and len(form.data["ports"]) == 1
    form.vars.item(2, 1).setText("30")  # the patch length's start, through the form
    data = json.loads(page.editor.toPlainText())
    assert data["variables"]["pl"]["value"] == 30 and data["variables"]["pl"]["tune"] is True
    page.check()
    assert page.valid
    form.vars.item(2, 3).setText("31")  # min above the value: the same check catches it
    page.check()
    assert not page.valid and "min < value < max" in page.problems.text()


def test_guided_form_builds_an_antenna_from_blank(window: Any) -> None:
    page = window.custom
    page.new_blank()
    form = page.form
    assert form.shape_list.count() == 0 and not page.valid
    form._add_shape("box")
    form._add_shape("rectangle")
    form._add_shape("polyline")
    form.shape_list.setCurrentRow(1)
    editor = form._shape_box
    editor.metal.setChecked(True)  # the rectangle is a metal sheet
    editor.name.setText("Ground")
    editor._rename()
    form._new_port()
    form._add_operation("subtract")
    data = json.loads(page.editor.toPlainText())
    assert [o["type"] for o in data["objects"]] == ["box", "rectangle", "polyline"]
    assert data["objects"][1]["name"] == "Ground" and data["pec"] == ["Ground"]
    assert data["ports"][0]["type"] == "lumped" and data["operations"][0]["op"] == "subtract"


def test_json_view_and_form_stay_in_step(window: Any) -> None:
    page = window.custom
    page.view.set_index(1)  # JSON
    text = page.editor.toPlainText().replace("2.45 GHz inset-fed patch", "Edited in JSON")
    page.editor.setPlainText(text)
    page.view.set_index(0)  # back to the form: it shows the JSON as edited
    assert page.form.name.text() == "Edited in JSON" and page.form.isEnabled()
    page.view.set_index(1)
    page.editor.setPlainText("{ broken")
    page.view.set_index(0)
    assert not page.form.isEnabled() and "syntax error" in page.form_error.text()


def test_spec_json_is_written_one_item_per_line() -> None:
    from antenna_studio.custom.build import load
    from antenna_studio.gui.pages.custom import example_text
    from antenna_studio.gui.spec_form import dump_spec, parse_value

    data = json.loads(example_text())
    text = dump_spec(data)
    assert json.loads(text) == data and load(json.loads(text)).spec.name == data["name"]
    assert '    "pl": {' in text and text.count("\n") < 40
    assert parse_value("2") == 2 and parse_value("2.5") == 2.5 and parse_value(" pw/2 ") == "pw/2"
