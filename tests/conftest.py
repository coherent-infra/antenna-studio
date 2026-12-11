"""Shared test configuration. Tests marked `aedt` need a licensed AEDT install: `pytest -m aedt`."""

import os
import re

import pytest

_AEDT_ENV = re.compile(r"^ANSYSEM(SV)?_ROOT\d+$")


@pytest.fixture(autouse=True)
def _hide_installed_aedt(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests must not see the AEDT installed on the machine running them.

    AEDT's installer sets ANSYSEM(SV)_ROOT<version> system-wide; left visible, discovery tests
    would find the real install. Tests marked ``aedt`` use the real install and keep them.
    """
    if request.node.get_closest_marker("aedt"):
        return
    for name in [n for n in os.environ if _AEDT_ENV.match(n)]:
        monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_update_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """The desktop app's new-version check would ask GitHub; tests never go online."""
    monkeypatch.setenv("ANTENNA_STUDIO_UPDATES__CHECK", "false")


@pytest.fixture
def sketch_antenna(monkeypatch: pytest.MonkeyPatch) -> object:
    """Registers a synthesis-only antenna (no solver model) for one test, like a third-party plug-in."""
    from fakes import SketchAntenna  # tests/unit is on sys.path once a test module there is imported

    from antenna_studio.core import registry

    d = SketchAntenna()
    monkeypatch.setitem(registry._load(), d.key, d)
    return d


@pytest.fixture(autouse=True)
def _checks_agree_with_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every tuner run in any test also checks that the tuner's ``checks()`` agree with its verdict:
    a success has no failed check, and a failure has at least one failed or unmeasured check."""
    from antenna_studio.tuning import aperture, dual, multi, notch, polarisation, project, resonance, slot, wideband

    classes = [
        resonance.ResonanceTuner, slot.SlotTuner, polarisation.CpTuner, wideband.ShapeTuner, notch.NotchTuner,
        project.ProjectTuner, dual.DualResonanceTuner, aperture.HornTuner, aperture.HelixTuner,
        multi.IsolatedPairTuner, multi.ConjugateTuner, multi.SwitchedTuner,
    ]  # fmt: skip
    for cls in classes:
        original = cls.__dict__.get("run")
        if original is None:  # inherited: the parent's wrapper covers it
            continue

        def wrapped(self: object, *args: object, _original: object = original, **kwargs: object) -> object:
            res = _original(self, *args, **kwargs)  # type: ignore[operator]
            checks = self.checks(res)  # type: ignore[attr-defined]
            states = [c.passed for c in checks]
            if res.success:
                assert False not in states, f"{type(self).__name__} succeeded but a check failed: {checks}"
            elif states:
                assert False in states or None in states, (
                    f"{type(self).__name__} failed but every check passed: {checks}"
                )
            return res

        monkeypatch.setattr(cls, "run", wrapped)
