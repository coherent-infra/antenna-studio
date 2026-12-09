"""Every antenna's synthesis reproduces the recorded reference values (tests/data/synthesis_reference.json).

The reference was recorded from an independently verified implementation. A failure here means a
design equation changed: if the change is intended, regenerate the file and explain it in CHANGELOG.md.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from antenna_studio.core import registry
from antenna_studio.core.models import DesignRequest

DATA = json.loads((Path(__file__).parents[1] / "data" / "synthesis_reference.json").read_text(encoding="utf-8"))
CASES: list[dict[str, Any]] = DATA["cases"]
TOL: float = DATA["rel_tol"]


def _id(i: int, c: dict[str, Any]) -> str:
    r = c["request"]
    sub = (r["substrate"] or {"name": "free"})["name"].split()[-1]
    return f"{r['antenna']}-{r['f0_ghz']:g}GHz-{sub}-{i}"


@pytest.mark.parametrize("case", CASES, ids=[_id(i, c) for i, c in enumerate(CASES)])
def test_reference(case: dict[str, Any]) -> None:
    req = DesignRequest(**case["request"])
    got = registry.get(req.antenna).synthesize(req)
    assert list(got) == list(case["expected"]), "same quantities in the same order"
    for k, v in case["expected"].items():
        assert math.isclose(got[k], v, rel_tol=TOL, abs_tol=1e-12), k


def test_reference_covers_every_antenna() -> None:
    assert {c["request"]["antenna"] for c in CASES} == set(registry.keys())
