from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from antenna_studio.cli.main import app
from antenna_studio.config.settings import load_settings
from antenna_studio.core.errors import InsufficientDiskSpaceError
from antenna_studio.utils import system

runner = CliRunner()


# ------------------------------------------------------------------ settings
def test_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTENNA_STUDIO_AEDT__VERSION", raising=False)
    s = load_settings(tmp_path / "missing.toml")
    assert s.aedt.version is None and s.aedt.non_graphical is False
    assert s.projects.dir.name == "projects" and s.projects.min_free_gb == 3.0


def test_priority_override_env_toml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / "config.toml"
    cfg.write_text('[aedt]\nversion = "2023.1"\nnon_graphical = true\n[projects]\nmin_free_gb = 5\n')
    assert load_settings(cfg).aedt.version == "2023.1"
    monkeypatch.setenv("ANTENNA_STUDIO_AEDT__VERSION", "2024.2")
    s = load_settings(cfg)
    assert s.aedt.version == "2024.2"  # env beats file
    assert s.aedt.non_graphical is True  # untouched file values survive the merge
    assert s.projects.min_free_gb == 5
    assert load_settings(cfg, projects={"min_free_gb": 1}).projects.min_free_gb == 1  # override beats all


# ------------------------------------------------------------------ system
def test_process_names_cover_linux() -> None:
    assert {"ansysedt", "ansysedt.exe", "ansysedtsv"} <= system.AEDT_PROCESS_NAMES


def test_disk_space_guard(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(system, "disk_status", lambda p: [system.DiskStatus("projects", p, 4.0)])
    assert system.check_disk_space(tmp_path, 3.0)  # warning: below 2x
    monkeypatch.setattr(system, "disk_status", lambda p: [system.DiskStatus("projects", p, 1.0)])
    with pytest.raises(InsufficientDiskSpaceError):
        system.check_disk_space(tmp_path, 3.0)


def test_disk_status_for_a_folder_that_does_not_exist_yet(tmp_path: Path) -> None:
    st = system.disk_status(tmp_path / "not" / "yet")
    assert st and st[0].free_gb > 0


# ------------------------------------------------------------------ CLI
def test_cli_list() -> None:
    r = runner.invoke(app, ["list", "--json"])
    assert r.exit_code == 0
    keys = [i["key"] for i in json.loads(r.output)]
    assert len(keys) == 17 and "vivaldi" in keys


def test_cli_synth_json() -> None:
    r = runner.invoke(app, ["synth", "patch", "--f0", "2.45GHz", "--substrate", "FR4", "--h", "1.6mm", "--json"])
    assert r.exit_code == 0, r.output
    out = json.loads(r.output)
    assert out["antenna"] == "patch" and 27 < out["values"]["patch_L_mm"] < 30


def test_cli_synth_extra_parameter() -> None:
    r = runner.invoke(app, ["synth", "yagi", "--f0", "1GHz", "-p", "n_directors=5", "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["values"]["directors"] == 5


def test_cli_synth_reports_input_errors() -> None:
    r = runner.invoke(app, ["synth", "patch", "--f0", "2.45GHz"])
    assert r.exit_code == 1
    assert "substrate" in r.output


def test_cli_doctor_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    root = tmp_path / "v242" / "AnsysEM"
    root.mkdir(parents=True)
    (root / "ansysedt.exe").write_text("")
    monkeypatch.setenv("ANSYSEM_ROOT242", str(root))
    monkeypatch.setattr("antenna_studio.solver.aedt.discovery.WINDOWS_PATTERNS", ())
    monkeypatch.setattr("antenna_studio.solver.aedt.discovery.LINUX_PATTERNS", ())
    r = runner.invoke(app, ["doctor", "--json", "--config", str(tmp_path / "none.toml")])
    assert r.exit_code == 0, r.output
    rep = json.loads(r.output)
    assert rep["selected"] == "2024 R2"
    assert rep["installs"][0]["executable"].endswith("ansysedt.exe")


def test_cli_doctor_text_without_aedt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for k in list(__import__("os").environ):
        if k.upper().startswith("ANSYSEM"):
            monkeypatch.delenv(k)
    monkeypatch.setattr("antenna_studio.solver.aedt.discovery.WINDOWS_PATTERNS", ())
    monkeypatch.setattr("antenna_studio.solver.aedt.discovery.LINUX_PATTERNS", ())
    r = runner.invoke(app, ["doctor", "--config", str(tmp_path / "none.toml")])
    assert r.exit_code == 0
    assert "none found" in r.output


def test_version_flag_and_command_agree() -> None:
    import antenna_studio

    for args in (["--version"], ["version"]):
        r = runner.invoke(app, args)
        assert r.exit_code == 0 and r.output.strip() == antenna_studio.__version__
