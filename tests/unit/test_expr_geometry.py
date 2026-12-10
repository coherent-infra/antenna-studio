from __future__ import annotations

import math

import pytest

from antenna_studio import registry
from antenna_studio.core import expr as ex
from antenna_studio.core.errors import DesignInputError
from antenna_studio.core.geometry import (
    Box,
    Cylinder,
    LumpedPort,
    Material,
    Model,
    Polygon,
    Rectangle,
    SolvePlan,
    Variable,
)


# ------------------------------------------------------------------ expressions
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a/2 + gap", 6.0),
        ("-(a + 6*b)/2", -8.0),
        ("a**2", 100.0),
        ("sqrt(a*a) + max(1, b, 0.5)", 11.0),
        ("2*pi", 2 * math.pi),
        (3.5, 3.5),
        (0, 0.0),
    ],
)
def test_evaluate(text: ex.Expr, expected: float) -> None:
    assert ex.evaluate(text, {"a": 10, "b": 1, "gap": 1}) == pytest.approx(expected)


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os')",
        "a.real",
        "a[0]",
        "lambda: 1",
        "open('x')",
        "sqrt(x=1)",
        "a if a else b",
        "'text'",
        "True",
        "a <",
    ],
)
def test_evaluate_refuses_unsafe_or_invalid(text: str) -> None:
    with pytest.raises(DesignInputError):
        ex.evaluate(text, {"a": 1.0, "b": 2.0})


def test_evaluate_errors_are_explicit() -> None:
    with pytest.raises(DesignInputError, match="unknown variable 'zz'"):
        ex.evaluate("zz + 1", {})
    with pytest.raises(DesignInputError, match="division by zero"):
        ex.evaluate("1/(a-a)", {"a": 1})
    with pytest.raises(DesignInputError, match="sqrt"):
        ex.evaluate("sqrt(-1)", {})
    with pytest.raises(DesignInputError):
        ex.evaluate(True, {})


def test_names() -> None:
    assert ex.names("patch_W/2 + sqrt(gap) * pi") == {"patch_W", "gap"}
    assert ex.names(4.0) == set()


# ------------------------------------------------------------------ models
def _tiny(**changes: object) -> Model:
    base: dict[str, object] = {
        "name": "t",
        "variables": (Variable("w", 10.0), Variable("h", 2.0)),
        "materials": (Material("diel", 3.0, 0.001),),
        "shapes": (
            Box("Sub", ("-w/2", "-w/2", 0), ("w", "w", "h"), "diel"),
            Rectangle("Gnd", "XY", ("-w/2", "-w/2", 0), ("w", "w")),
            Polygon("Port", ((0, 0, 0), (1, 0, 0), (1, 0, "h"), (0, 0, "h")), conductor=False),
            Cylinder("Pin", "Z", (3, 3, 0), 0.5, "h", "pec"),
        ),
        "ports": (LumpedPort("P1", "Port", (0.5, 0, 0), (0.5, 0, "h")),),
        "plan": SolvePlan(2.0, 1.0, 3.0, 11),
    }
    base.update(changes)
    return Model(**base)  # type: ignore[arg-type]


def test_tiny_model_is_valid_and_measurable() -> None:
    m = _tiny()
    m.validate()
    assert m.bounds() == ((-5.0, -5.0, 0.0), (5.0, 5.0, 2.0))
    assert m.bounds(w=20.0)[1][0] == 10.0
    assert m.with_values(h=3.0).variable("h").value == 3.0
    assert m.variable("h").value == 2.0  # models are immutable
    cyl = m.points(m.shape("Pin"))
    assert cyl == [(2.5, 2.5, 0.0), (3.5, 3.5, 2.0)]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"variables": (Variable("w", 1.0), Variable("w", 2.0), Variable("h", 1.0))}, "duplicate variable"),
        ({"ports": ()}, "at least one port"),
        ({"materials": ()}, "undefined material"),
        ({"ports": (LumpedPort("P1", "Nope", (0, 0, 0), (0, 0, 1)),)}, "needs sheet"),
        ({"ports": (LumpedPort("P1", "Gnd", (0, 0, 0), (0, 0, 1)),)}, "must not be a conductor"),
        ({"ports": (LumpedPort("P1", "Port", (0, 0, 0), (0, 0, "zz")),)}, "unknown variable"),
        ({"variables": (Variable("w", -1.0), Variable("h", 2.0))}, "non-positive"),
    ],
)
def test_validate_catches_mistakes(changes: dict[str, object], message: str) -> None:
    with pytest.raises(DesignInputError, match=message):
        _tiny(**changes).validate()


def test_unknown_override_is_an_error() -> None:
    with pytest.raises(DesignInputError, match="no variable"):
        _tiny().values(nope=1.0)


def test_solve_plan_checks_and_padding() -> None:
    assert SolvePlan(2.0, 1.0, 3.0, 11).pad == pytest.approx(299.792458 / 4)
    assert SolvePlan(2.0, 1.0, 3.0, 11, pad_mm=10).pad == 10
    with pytest.raises(DesignInputError):
        SolvePlan(2.0, 3.0, 1.0, 11)
    with pytest.raises(DesignInputError):
        SolvePlan(2.0, 1.0, 3.0, 1)


# ------------------------------------------------------------------ patch model
def test_patch_model_matches_synthesis_and_layout() -> None:
    patch = registry.get("patch")
    req = patch.request(f0=2.4, substrate="FR4", h=1.6)
    d = patch.synthesize(req)
    m = patch.model(req)
    vals = m.values()
    assert vals["patch_L"] == pytest.approx(d["patch_L_mm"])
    assert vals["patch_W"] == pytest.approx(d["patch_W_mm"])
    assert vals["inset_y"] == pytest.approx(d["inset_depth_mm"])
    (x0, y0, z0), (x1, _, z1) = m.bounds()
    assert (z0, z1) == (0.0, pytest.approx(1.6))
    assert x1 - x0 == pytest.approx(vals["patch_W"] + 6 * 1.6)  # substrate margin
    assert y0 == pytest.approx(-vals["feed_len"])
    patch_pts = m.points(m.shape("Patch"))
    assert max(p[1] for p in patch_pts) == pytest.approx(vals["patch_L"])
    assert all(p[2] == pytest.approx(1.6) for p in patch_pts)
    assert m.ports[0].sheet == "PortSheet"
    assert m.materials[0].er == pytest.approx(4.4)
    assert m.plan.sweep_start_ghz == pytest.approx(0.7 * 2.4)
    assert patch.can_build
    assert all(d.can_build for d in registry.all_antennas())


def test_patch_model_keeps_a_valid_inset_when_synthesis_gives_none() -> None:
    m = registry.get("patch").model(f0=2.4, substrate="Custom", er=1.2, tand=0.0, h=0.2)
    assert m.values()["inset_y"] >= 0.02 * m.values()["patch_L"]


def test_bare_offsets_find_numbers_added_to_lengths() -> None:
    lengths = {"Rd", "W", "t_len"}
    assert ex.bare_offsets("Rd + 0.5", lengths) == [0.5]
    assert ex.bare_offsets("-(Rd - 2)", lengths) == [2.0]
    assert ex.bare_offsets("1 - Rd + Rd*0.9", lengths) == [1.0]
    assert ex.bare_offsets("t_len + ovl", lengths) == []
    assert ex.bare_offsets("0.5*W + Rd", lengths) == []  # a scaled length is fine
    assert ex.bare_offsets("(exp(rn*0.5) - 1)/(exp(rn) - 1)", lengths) == []  # dimensionless
    assert ex.bare_offsets("Rd + 0", lengths) == []
    assert ex.bare_offsets(2.0, lengths) == []
