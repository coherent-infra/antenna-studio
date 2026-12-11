"""Opening a run's HFSS project in the AEDT desktop."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, ClassVar

import pytest
from typer.testing import CliRunner

from antenna_studio.cli.main import app
from antenna_studio.solver.aedt import launch
from antenna_studio.solver.aedt.discovery import AedtInstall
from antenna_studio.solver.aedt.launch import OpenProjectError, find_project, latest_run, open_in_aedt


def _run(folder: Path, name: str = "patch_2p45GHz_1", recorded_in: Path | None = None) -> Path:
    folder.mkdir(parents=True)
    project = folder / f"{name}.aedt"
    project.write_text("$begin 'AnsoftProject'\n", encoding="utf-8")
    recorded = (recorded_in or folder) / project.name
    (folder / "result.json").write_text(json.dumps({"project": str(recorded)}), encoding="utf-8")
    return project


def _install(tmp_path: Path) -> AedtInstall:
    root = tmp_path / "AnsysEM"
    root.mkdir()
    (root / "ansysedt.exe").write_text("", encoding="utf-8")
    return AedtInstall("2025.2", root, False, "test")


class _Popen:
    calls: ClassVar[list[tuple[list[str], dict[str, Any]]]] = []

    def __init__(self, args: list[str], **kwargs: Any) -> None:
        _Popen.calls.append((args, kwargs))
        self.pid = 4242


@pytest.fixture
def popen(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], dict[str, Any]]]:
    _Popen.calls = []
    monkeypatch.setattr(subprocess, "Popen", _Popen)
    monkeypatch.setattr(launch, "running_aedt_pids", list)
    return _Popen.calls


# ------------------------------------------------------------------ finding the project
def test_a_run_folder_names_its_project(tmp_path: Path) -> None:
    project = _run(tmp_path / "run")
    assert find_project(tmp_path / "run") == project
    assert find_project(tmp_path / "run" / "result.json") == project
    assert find_project(project) == project


def test_a_moved_run_folder_still_finds_its_project(tmp_path: Path) -> None:
    project = _run(tmp_path / "moved", recorded_in=tmp_path / "old" / "place")
    assert find_project(tmp_path / "moved") == project


def test_a_folder_without_a_project_is_explained(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    with pytest.raises(OpenProjectError, match="no HFSS project"):
        find_project(tmp_path / "empty")
    with pytest.raises(OpenProjectError, match="no run folder"):
        find_project(tmp_path / "missing")


def test_several_projects_need_the_file_named(tmp_path: Path) -> None:
    folder = tmp_path / "two"
    folder.mkdir()
    for n in ("a", "b"):
        (folder / f"{n}.aedt").write_text("", encoding="utf-8")
    with pytest.raises(OpenProjectError, match="several projects"):
        find_project(folder)


def test_the_newest_run_is_found(tmp_path: Path) -> None:
    _run(tmp_path / "old")
    _run(tmp_path / "new")
    past = time.time() - 3600
    os.utime(tmp_path / "old" / "result.json", (past, past))
    assert latest_run(tmp_path) == tmp_path / "new"
    with pytest.raises(OpenProjectError, match="no runs"):
        latest_run(tmp_path / "old")


# ------------------------------------------------------------------ launching
def test_aedt_is_started_on_its_own_with_the_project(tmp_path: Path, popen: list[Any]) -> None:
    project = _run(tmp_path / "run")
    install = _install(tmp_path)
    opened = open_in_aedt(project, install)
    assert opened.pid == 4242 and opened.project == project
    ((args, kwargs),) = popen
    assert args[:2] == [str(install.root / "ansysedt.exe"), "-RunScript"]
    script = Path(args[2]).read_text(encoding="utf-8")
    assert f"OpenProject({project.as_posix()!r})" in script
    assert "SetActiveDesign" in script and "FitAll" in script
    compile(script, "show_design", "exec")  # valid Python for AEDT's script engine
    assert kwargs["cwd"] == str(project.parent)
    assert kwargs["stdout"] is subprocess.DEVNULL  # nothing ties AEDT to this process


def test_a_project_open_in_a_running_aedt_is_not_opened_twice(
    tmp_path: Path, popen: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _run(tmp_path / "run")
    project.with_name(project.name + ".lock").write_text("", encoding="utf-8")
    monkeypatch.setattr(launch, "running_aedt_pids", lambda: [99])
    with pytest.raises(OpenProjectError, match="open in an AEDT already"):
        open_in_aedt(project, _install(tmp_path))
    assert not popen


def test_a_stale_lock_without_aedt_running_does_not_block(tmp_path: Path, popen: list[Any]) -> None:
    project = _run(tmp_path / "run")
    project.with_name(project.name + ".lock").write_text("", encoding="utf-8")
    open_in_aedt(project, _install(tmp_path))
    assert len(popen) == 1


def test_an_install_without_its_program_is_explained(tmp_path: Path, popen: list[Any]) -> None:
    project = _run(tmp_path / "run")
    with pytest.raises(OpenProjectError, match="no AEDT program"):
        open_in_aedt(project, AedtInstall("2025.2", tmp_path, False, "test"))


# ------------------------------------------------------------------ command line
def test_cli_open_defaults_to_the_newest_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _run(tmp_path / "runs" / "r1")
    seen: list[Path] = []

    def fake_open(target: Path, settings: Any) -> launch.Opened:
        seen.append(Path(target))
        return launch.Opened(project, AedtInstall("2025.2", tmp_path, False, "test"), 1)

    monkeypatch.setattr(launch, "open_run", fake_open)
    monkeypatch.setenv("ANTENNA_STUDIO_PROJECTS__DIR", str(tmp_path / "runs"))
    res = CliRunner().invoke(app, ["open", "--config", str(tmp_path / "none.toml")])
    assert res.exit_code == 0, res.output
    assert seen == [tmp_path / "runs" / "r1"]
    assert "Opening patch_2p45GHz_1.aedt in AEDT 2025 R2" in res.output


def test_cli_open_explains_a_missing_run(tmp_path: Path) -> None:
    res = CliRunner().invoke(app, ["open", str(tmp_path / "nope"), "--config", str(tmp_path / "none.toml")])
    assert res.exit_code == 1
    assert "no run folder" in res.output
