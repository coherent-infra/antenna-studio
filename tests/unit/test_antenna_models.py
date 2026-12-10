"""Every antenna that builds in HFSS: its model is valid, drawable and tunable as declared."""

from __future__ import annotations

from dataclasses import replace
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


# ------------------------------------------------------------------ microstrip layouts
def _box(model: Any, shape: Any, vals: dict[str, float]) -> tuple[float, float, float, float]:
    pts = model.points(shape, vals)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _overlap(a: tuple[float, ...], b: tuple[float, ...], margin: float = 0.0) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > margin and min(a[3], b[3]) - max(a[1], b[1]) > margin


@pytest.mark.parametrize("n", [2, 4])
@pytest.mark.parametrize("inset_end", ["lo", "hi"])
def test_array_feed_network_stays_connected(n: int, inset_end: str) -> None:
    a = registry.get("patch_array")
    req = a.request(f0=2.4, substrate="FR4", h=1.6, n_elements=n)
    m = a.model(req)
    t = a.tuner(req, m)
    assert t.match is not None
    lo, hi = t.match.bounds(m.values())
    vals = m.values(inset_y=lo if inset_end == "lo" else hi)
    (group,) = m.merge
    boxes = {name: _box(m, m.shape(name), vals) for name in group}
    seen, todo = {group[0]}, [group[0]]
    while todo:
        cur = todo.pop()
        for other, b in boxes.items():
            if other not in seen and _overlap(boxes[cur], b):
                seen.add(other)
                todo.append(other)
    assert seen == set(group)
    feed = boxes["FeedLine"]
    assert feed[1] == pytest.approx(-vals["feed_len"])  # the line still reaches the port


@pytest.mark.parametrize("n", [2, 4])
@pytest.mark.parametrize("f0", [0.9, 2.4, 5.8])
def test_array_branches_are_whole_half_waves(n: int, f0: float) -> None:
    import math

    from antenna_studio.constants import C_MM_GHZ
    from antenna_studio.core.transmission_lines import eps_eff_ms

    d = registry.get("patch_array").synthesize(f0=f0, substrate="FR4", h=1.6, n_elements=n)
    lam = C_MM_GHZ / f0

    def lam_g(w: float) -> float:
        return lam / math.sqrt(eps_eff_ms(w / 1.6, 4.4))

    tl, w50 = d["xfmr_len_mm"], d["feed_width_mm"]
    # 50 ohm part of each element branch, measured from the feed point at the bottom of the notch
    across = d["spacing_mm"] / 2 - tl
    assert d["inset_depth_mm"] + d["stem_mm"] + across == pytest.approx(d["branch_mm"])
    assert d["branch_mm"] == pytest.approx(d["branch_half_waves"] * lam_g(w50) / 2)
    assert d["branch_mm"] - across - 0.45 * 1.33 * d["patch_L_mm"] >= 3.0  # room for any inset
    assert tl == pytest.approx(lam_g(d["xfmr_width_mm"]) / 4)
    if n == 4:
        level2 = d["drop_mm"] + d["spacing_mm"] - tl
        assert level2 == pytest.approx(d["drop_half_waves"] * lam_g(w50) / 2)
        assert d["drop_mm"] > 2 * w50  # the second tee clears the first


@pytest.mark.parametrize("gap_end", ["lo", "hi"])
def test_ebg_cells_clear_the_patch_and_each_other(gap_end: str) -> None:
    a = registry.get("ebg_patch")
    req = a.request(f0=2.4, substrate="FR4", h=1.6)
    m = a.model(req)
    ref = a.tuner(req, m).refine
    assert ref is not None
    vals = m.values(ebg_g=ref.lo if gap_end == "lo" else ref.hi)
    w, length, fw = vals["patch_W"], vals["patch_L"], vals["feed_w"]
    keep_out = [(-w / 2, 0.0, w / 2, length), (-fw / 2, -vals["feed_len"], fw / 2, 0.0)]
    cells = [_box(m, s, vals) for s in m.shapes if s.name.startswith("EBG")]
    board = _box(m, m.shape("Ground"), vals)
    assert len(cells) >= 8
    for i, c in enumerate(cells):
        assert not any(_overlap(c, k) for k in keep_out)
        assert not any(_overlap(c, d) for d in cells[i + 1 :])
        assert board[0] < c[0] and c[2] < board[2] and board[1] < c[1] and c[3] < board[3]


def test_holes_and_merges_are_drawn() -> None:
    patch = registry.get("patch").model(f0=2.4, substrate="FR4", h=1.6)
    slot = (("-2", 5, "sub_h"), ("2", 5, "sub_h"), ("2", 10, "sub_h"), ("-2", 10, "sub_h"))
    holed = replace(
        patch,
        shapes=tuple(replace(s, holes=(slot,)) if s.name == "Patch" else s for s in patch.shapes),
    )
    holed.validate()
    h = FakeHfss()
    render(h, holed)
    sub = [c for c in h.calls if c[0] == "subtract"]
    assert sub and sub[0][1][0] == "Patch" and sub[0][1][1] == ["Patch_hole1"]
    h = FakeHfss()
    m = registry.get("patch_array").model(f0=2.4, substrate="FR4", h=1.6)
    render(h, m)
    (unite,) = [c for c in h.calls if c[0] == "unite"]
    assert unite[1][0] == list(m.merge[0])
    (pec,) = [c for c in h.calls if c[0] == "assign_perfecte_to_sheets"]
    assert pec[1][0] == ["Ground", "Elem1"]  # merged pieces are one conductor now


@pytest.mark.parametrize("inset_frac", [0.02, 0.25, 0.45])
def test_array_branch_length_does_not_change_with_the_inset(inset_frac: float) -> None:
    from antenna_studio.core import expr as ex

    m = registry.get("patch_array").model(f0=2.4, substrate="FR4", h=1.6, n_elements=2)
    vals = m.values()
    vals["inset_y"] = inset_frac * vals["patch_L"]
    elem = m.shape("Elem1")
    feed_y = ex.evaluate(elem.points[2][1], vals)  # the feed point, at the bottom of the notch
    stem_y = ex.evaluate(elem.points[0][1], vals)  # where the element line meets the bus
    assert feed_y == pytest.approx(vals["inset_y"])
    assert (feed_y - stem_y) + vals["arr_d"] / 2 - vals["tl"] == pytest.approx(vals["branch"])
    assert stem_y < 0
