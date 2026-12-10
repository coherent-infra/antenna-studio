"""AEDT discovery, the PyAEDT compatibility shim and the session lifecycle, with fake installs and fake APIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from antenna_studio.core.errors import SolverNotFoundError
from antenna_studio.solver.aedt import compat, discovery
from antenna_studio.solver.aedt.discovery import AedtInstall, find_installs, normalise_version, select_install
from antenna_studio.solver.aedt.session import AedtSession, SessionOptions


# ------------------------------------------------------------------ discovery
@pytest.mark.parametrize("text", ["2024.2", "2024 R2", "2024R2", "24.2", "24R2", "242", "v242", "2024r2"])
def test_normalise_version(text: str) -> None:
    assert normalise_version(text) == "2024.2"


def test_normalise_version_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="cannot read"):
        normalise_version("latest")


def _fake_install(tmp: Path, name: str, exe: str = "ansysedt.exe") -> Path:
    root = tmp / name
    root.mkdir(parents=True)
    (root / exe).write_text("")
    return root


def test_env_variables_are_read(tmp_path: Path) -> None:
    r221 = _fake_install(tmp_path, "v221/Win64")
    r242 = _fake_install(tmp_path, "v242/AnsysEM")
    sv = _fake_install(tmp_path, "Student/v242/AnsysEM", "ansysedtsv.exe")
    env = {"ANSYSEM_ROOT221": str(r221), "ANSYSEM_ROOT242": str(r242), "ANSYSEMSV_ROOT242": str(sv), "PATH": "x"}
    found = find_installs(env=env, patterns=())
    assert [(i.version, i.student) for i in found] == [("2024.2", False), ("2024.2", True), ("2022.1", False)]
    assert found[0].release == "2024 R2"
    assert found[1].release == "2024 R2 Student"
    assert found[1].executable == sv / "ansysedtsv.exe"


def test_folder_scan_and_dedup(tmp_path: Path) -> None:
    r = _fake_install(tmp_path, "ANSYS Inc/v251/AnsysEM")
    old = _fake_install(tmp_path, "AnsysEM/AnsysEM21.2/Win64")
    patterns = [str(tmp_path / "ANSYS Inc" / "v*" / "AnsysEM"), str(tmp_path / "AnsysEM" / "AnsysEM*" / "Win64")]
    found = find_installs(env={"ANSYSEM_ROOT251": str(r)}, patterns=patterns)
    assert [i.version for i in found] == ["2025.1", "2021.2"]  # the env var and the scan found v251 once
    assert found[1].root == old


def test_explicit_root_comes_first(tmp_path: Path) -> None:
    r = _fake_install(tmp_path, "cvmfs/ansys/v232/AnsysEM", "ansysedt")
    newer = _fake_install(tmp_path, "v251/AnsysEM")
    found = find_installs(env={"ANSYSEM_ROOT251": str(newer)}, explicit_root=r, patterns=())
    assert found[0].version == "2023.2" and found[0].source == "setting aedt.root"
    assert select_install(found).root == r
    assert found[0].executable == r / "ansysedt"


def test_select_install(tmp_path: Path) -> None:
    a = AedtInstall("2024.2", tmp_path, False, "t")
    b = AedtInstall("2023.1", tmp_path, False, "t")
    s = AedtInstall("2024.2", tmp_path, True, "t")
    assert select_install([a, s, b]) is a
    assert select_install([a, s, b], version="2023R1") is b
    assert select_install([a, s, b], student=True) is s
    with pytest.raises(SolverNotFoundError, match="not installed"):
        select_install([a, b], version="2022.1")
    with pytest.raises(SolverNotFoundError, match="No Ansys"):
        select_install([])


# ------------------------------------------------------------------ compat
class OlderHfss:  # older PyAEDT 0.6 signature
    def __init__(self, projectname=None, designname=None, solution_type=None, setup_name=None,
                 specified_version=None, non_graphical=False, new_desktop_session=False,
                 close_on_exit=False, student_version=False) -> None:  # fmt: skip
        self.kw = dict(locals())
        self.released: dict[str, Any] | None = None
        self.events: list[str] = []

    def save_project(self) -> bool:
        self.events.append("save")
        return True

    def release_desktop(self, close_projects=True, close_desktop=True) -> None:
        self.events.append("release")
        self.released = {"close_projects": close_projects, "close_desktop": close_desktop}


class ModernHfss:  # current PyAEDT (ansys.aedt.core) signature
    def __init__(self, project=None, design=None, solution_type=None, setup=None, version=None,
                 non_graphical=False, new_desktop=True, close_on_exit=False, student_version=False,
                 machine="", port=0, aedt_process_id=None, remove_lock=False) -> None:  # fmt: skip
        self.kw = dict(locals())
        self.released: dict[str, Any] | None = None
        self.events: list[str] = []

    def save_project(self) -> bool:
        self.events.append("save")
        return True

    def release_desktop(self, close_projects=True, close_desktop=True) -> None:
        self.events.append("release")
        self.released = {"close_projects": close_projects, "close_desktop": close_desktop}


def test_map_kwargs_older_names() -> None:
    kw = compat.map_kwargs(OlderHfss.__init__, project="p", design="d", version="2022.1", new_desktop=True)
    assert kw == {"projectname": "p", "designname": "d", "specified_version": "2022.1", "new_desktop_session": True}


def test_map_kwargs_modern_names() -> None:
    kw = compat.map_kwargs(
        ModernHfss.__init__, project="p", design="d", version="2024.2", new_desktop=True, student_version=None
    )
    assert kw == {"project": "p", "design": "d", "version": "2024.2", "new_desktop": True}


def test_map_kwargs_var_keyword_uses_newest_name() -> None:
    def f(**kwargs: Any) -> None: ...

    assert compat.map_kwargs(f, version="2024.2") == {"version": "2024.2"}


def test_map_kwargs_unknown_is_an_error() -> None:
    def f(project: str) -> None: ...

    with pytest.raises(TypeError, match="accepts none"):
        compat.map_kwargs(f, version="2024.2")


@pytest.mark.parametrize(
    ("backend", "version", "plat", "expect"),
    [
        (compat.MODERN, "2024.2", "win32", None),
        (compat.MODERN, "2024.2", "linux", None),
        (compat.MODERN, "2022.1", "win32", "2022 R2 or newer"),
        (compat.OLDER, "2022.1", "win32", None),
        (compat.OLDER, "2022.1", "linux", "no gRPC"),
        (compat.OLDER, "2024.2", "win32", "predates"),
    ],
)
def test_compatibility_matrix(backend: str, version: str, plat: str, expect: str | None) -> None:
    b = compat.Backend(backend, "0.6.80" if backend == compat.OLDER else "0.18.0", "x")
    issues = compat.compatibility_issues(b, AedtInstall(version, Path("."), False, "t"), platform=plat)
    if expect is None:
        assert issues == []
    else:
        assert any(expect in i for i in issues)


def test_missing_backend_is_reported() -> None:
    assert compat.compatibility_issues(None, AedtInstall("2024.2", Path("."), False, "t"), "win32")


def test_detect_backend_without_pyaedt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compat, "_has_module", lambda module: False)
    assert compat.detect_backend() is None
    with pytest.raises(SolverNotFoundError, match="pip install"):
        compat.require_backend()


# ------------------------------------------------------------------ session
@pytest.fixture(autouse=True)
def _private_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sessions may set ANSYSEM*_ROOT variables; keep them out of the real process environment."""
    import os

    monkeypatch.setattr(os, "environ", dict(os.environ))


@pytest.mark.parametrize("cls", [OlderHfss, ModernHfss])
def test_session_opens_with_the_right_names(cls: type, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("antenna_studio.solver.aedt.session.running_aedt_pids", lambda: [])
    inst = AedtInstall("2023.2", Path("."), True, "t")
    backend = compat.Backend(compat.MODERN, "0.18.0", "x")
    with AedtSession(inst, SessionOptions(non_graphical=True), backend=backend, hfss_class=cls) as s:
        h = s.open("proj", "antenna")
        assert h.kw.get("project", h.kw.get("projectname")) == "proj"
        assert h.kw.get("version", h.kw.get("specified_version")) == "2023.2"
        assert h.kw["student_version"] is True
        assert h.kw["non_graphical"] is True
    assert h.released == {"close_projects": True, "close_desktop": True}  # headless: close everything
    assert h.events == ["save", "release"]  # AEDT drops unsaved solutions when a project closes


def test_graphical_session_leaves_aedt_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("antenna_studio.solver.aedt.session.running_aedt_pids", lambda: [123])
    inst = AedtInstall("2024.2", Path("."), False, "t")
    s = AedtSession(inst, backend=compat.Backend(compat.MODERN, "1", "x"), hfss_class=ModernHfss)
    h = s.open("p", "d")
    assert "student_version" not in h.kw or h.kw["student_version"] is False
    s.release()
    assert h.released == {"close_projects": False, "close_desktop": False}
    assert h.events == ["release"]  # project stays open for the user, nothing to save yet
    assert s.hfss is None


def test_release_still_releases_when_save_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("antenna_studio.solver.aedt.session.running_aedt_pids", lambda: [])

    class BrokenSave(ModernHfss):
        def save_project(self) -> bool:
            raise RuntimeError("disk full")

    inst = AedtInstall("2024.2", Path("."), False, "t")
    s = AedtSession(inst, SessionOptions(non_graphical=True), compat.Backend(compat.MODERN, "1", "x"), BrokenSave)
    h = s.open("p", "d")
    s.release()
    assert h.events == ["release"] and s.hfss is None


def test_attach_active_never_starts_a_desktop() -> None:
    inst = AedtInstall("2024.2", Path("."), False, "t")
    s = AedtSession(inst, backend=compat.Backend(compat.MODERN, "1", "x"), hfss_class=ModernHfss)
    h = s.attach_active()
    assert h.kw["new_desktop"] is False and h.kw["project"] is None


def test_discovery_module_has_patterns_for_both_os() -> None:
    assert discovery.WINDOWS_PATTERNS and discovery.LINUX_PATTERNS


def test_detect_backend_prefers_the_current_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compat, "_has_module", lambda module: True)
    monkeypatch.setattr(compat, "_dist_version", lambda: "1.11.0")
    b = compat.detect_backend()
    assert b is not None and (b.name, b.module, b.version_tuple) == (compat.MODERN, "ansys.aedt.core", (1, 11, 0))


def test_detect_backend_older_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compat, "_has_module", lambda module: module == "pyaedt")
    b = compat.detect_backend()
    assert b is not None and b.name == compat.OLDER and b.module == "pyaedt"


def test_env_var_names_follow_the_installer() -> None:
    assert AedtInstall("2025.2", Path("."), True, "t").env_var == "ANSYSEMSV_ROOT252"
    assert AedtInstall("2024.1", Path("."), False, "t").env_var == "ANSYSEM_ROOT241"
    assert AedtInstall("unknown", Path("."), False, "t").env_var is None


def test_session_exposes_an_install_found_by_folder_scan(tmp_path: Path) -> None:
    from antenna_studio.solver.aedt.session import expose_install

    env: dict[str, str] = {}
    expose_install(AedtInstall("2025.2", tmp_path, True, "install folder"), env)
    assert env == {"ANSYSEMSV_ROOT252": str(tmp_path)}
    env["ANSYSEMSV_ROOT252"] = "elsewhere"
    expose_install(AedtInstall("2025.2", tmp_path, True, "install folder"), env)
    assert env["ANSYSEMSV_ROOT252"] == "elsewhere"  # an installer's own value is never overwritten


def test_failure_to_start_aedt_is_a_solver_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from antenna_studio.core.errors import SolverError

    monkeypatch.setattr("antenna_studio.solver.aedt.session.running_aedt_pids", lambda: [])
    monkeypatch.setattr("antenna_studio.solver.aedt.session.expose_install", lambda inst: None)

    class Broken(ModernHfss):
        def __init__(self, **kw: Any) -> None:
            raise RuntimeError("AEDT is not installed on your system")

    s = AedtSession(
        AedtInstall("2025.2", Path("."), True, "t"), backend=compat.Backend(compat.MODERN, "1", "x"), hfss_class=Broken
    )
    with pytest.raises(SolverError, match="could not start AEDT 2025 R2 Student"):
        s.open("p", "d")
    with pytest.raises(SolverError) as e:
        s.open("p", "d")
    assert "earlier run is still open" not in str(e.value)  # nothing else was running
    monkeypatch.setattr("antenna_studio.solver.aedt.session.running_aedt_pids", lambda: [4242])
    with pytest.raises(SolverError, match="An AEDT from an earlier run is still open: close its window"):
        s.open("p", "d")
