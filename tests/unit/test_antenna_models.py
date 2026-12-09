"""Every antenna that builds in HFSS: its model is valid, drawable and tunable as declared."""

from __future__ import annotations

from typing import Any

import pytest
from fakes import FakeHfss

from antenna_studio import registry
from antenna_studio.antennas.yagi.model import REFLECTOR_RATIO, director_ratio
from antenna_studio.core.antenna import SubstrateUse
from antenna_studio.core.geometry import Circle, Cylinder, Rectangle
from antenna_studio.solver.aedt.render import check_tunable, render

BOARD = {"substrate": "FR4", "h": 1.6}


def _variants() -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for a in registry.all_antennas():
        if not a.can_build:
            continue
        if a.substrate_use in (SubstrateUse.NONE, SubstrateUse.OPTIONAL):
            out.append((a.key, {}))
        if a.substrate_use in (SubstrateUse.REQUIRED, SubstrateUse.OPTIONAL):
            out.append((a.key, dict(BOARD)))
    return out


VARIANTS = _variants()
IDS = [f"{k}-{'printed' if kw else 'free'}" for k, kw in VARIANTS]


def test_the_expected_antennas_build() -> None:
    assert {k for k, _ in VARIANTS} >= {"patch", "dipole", "monopole", "yagi"}


@pytest.mark.parametrize(("key", "kw"), VARIANTS, ids=IDS)
@pytest.mark.parametrize("f0", [0.9, 2.4, 10.0])
def test_model_is_valid_drawable_and_tunable(key: str, kw: dict[str, Any], f0: float) -> None:
    a = registry.get(key)
    req = a.request(f0=f0, **kw)
    model = a.model(req)
    tuner = a.tuner(req, model)
    knobs = [tuner.length_var] + ([tuner.match.var] if tuner.match else [])
    for k in knobs:
        model.variable(k)  # the tuner's knobs exist
    check_tunable(model, knobs)  # and never move a port
    if tuner.match is not None:
        lo, hi = tuner.match.bounds(model.values())
        assert lo <= model.values()[tuner.match.var] <= hi, "the starting match value is inside its bounds"
    h = FakeHfss()
    render(h, model)
    assert "lumped_port" in h.names()
    lo, hi = model.bounds()
    lam = 299.792458 / f0
    assert 0.2 * lam < max(hi[i] - lo[i] for i in range(3)) < 3 * lam  # a resonant antenna is about lambda/2 long
    assert tuner.f0_ghz == f0
    assert tuner.target_db == a.target_s11_db


@pytest.mark.parametrize(("key", "kw"), VARIANTS, ids=IDS)
def test_size_scales_inversely_with_frequency(key: str, kw: dict[str, Any]) -> None:
    a = registry.get(key)

    def span(f0: float) -> float:
        lo, hi = a.model(a.request(f0=f0, **kw)).bounds()
        return max(hi[i] - lo[i] for i in range(3))

    assert span(1.0) > 1.5 * span(2.0)


def test_printed_conductors_sit_on_the_board() -> None:
    for key in ("dipole", "monopole", "yagi"):
        m = registry.get(key).model(f0=2.4, **BOARD)
        vals = m.values()
        top = [s for s in m.shapes if isinstance(s, Rectangle) and s.name not in ("Ground", "PortSheet")]
        for s in top:
            assert all(p[2] == pytest.approx(vals["sub_h"]) for p in m.points(s, vals)), s.name


def test_wire_dipole_is_centred_and_the_right_length() -> None:
    m = registry.get("dipole").model(f0=2.4)
    (_, _, z0), (_, _, z1) = m.bounds()
    assert z0 == pytest.approx(-z1)
    assert z1 - z0 == pytest.approx(m.values()["dip_L"])


def test_wire_monopole_stands_on_a_disc() -> None:
    m = registry.get("monopole").model(f0=2.4)
    vals = m.values()
    ground = m.shape("Ground")
    assert isinstance(ground, Circle)
    (_, _, z0), (_, _, z1) = m.bounds()
    assert z0 == 0
    assert z1 == pytest.approx(vals["gap"] + vals["mono_L"])
    h = FakeHfss()
    render(h, m)
    assert "create_circle" in h.names()
    pec = next(c for c in h.calls if c[0] == "assign_perfecte_to_sheets")
    assert pec[1][0] == ["Ground"]


@pytest.mark.parametrize("n", [1, 3, 7])
def test_yagi_elements_follow_the_design_ratios(n: int) -> None:
    m = registry.get("yagi").model(f0=2.4, n_directors=n)
    vals = m.values()
    rods = {s.name: s for s in m.shapes if isinstance(s, Cylinder)}
    assert len([k for k in rods if k.startswith("Director")]) == n

    def length(name: str) -> float:
        (_, _, a), (_, _, b) = m.points(rods[name], vals)
        return b - a

    assert length("Reflector") == pytest.approx(REFLECTOR_RATIO * vals["drv_L"])
    for i in range(1, n + 1):
        assert length(f"Director{i}") == pytest.approx(director_ratio(i) * vals["drv_L"], rel=1e-3)
    assert length("Director1") < vals["drv_L"] < length("Reflector")
    lo, hi = m.bounds()
    assert lo[1] == pytest.approx(-vals["sp_r"] - vals["wire_r"])
    assert hi[1] == pytest.approx(n * vals["sp_d"] + vals["wire_r"])


def test_printed_yagi_board_covers_every_element() -> None:
    m = registry.get("yagi").model(f0=2.4, n_directors=4, **BOARD)
    vals = m.values()
    (bx0, by0, _), (bx1, by1, _) = m.points(m.shape("Substrate"), vals)
    for s in m.shapes:
        if isinstance(s, Rectangle):
            for x, y, _ in m.points(s, vals):
                assert bx0 <= x <= bx1 and by0 <= y <= by1, s.name


def test_wire_rods_are_faceted() -> None:
    for key in ("dipole", "monopole", "yagi"):
        m = registry.get(key).model(f0=2.4)
        rods = [s for s in m.shapes if isinstance(s, Cylinder)]
        assert rods and all(r.segments == 12 for r in rods), key
        h = FakeHfss()
        render(h, m)
        assert all(c[2]["num_sides"] == 12 for c in h.calls if c[0] == "create_cylinder")
