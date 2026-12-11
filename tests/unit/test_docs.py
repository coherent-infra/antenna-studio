"""The documentation pages generated from the code match the code."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "gen_docs.py"


def _gen_docs() -> ModuleType:
    if not SCRIPT.exists():  # a source distribution has no scripts/
        pytest.skip("scripts/gen_docs.py is not in this tree")
    spec = importlib.util.spec_from_file_location("gen_docs", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look the module up there
    spec.loader.exec_module(module)
    return module


def test_generated_pages_are_current() -> None:
    gen = _gen_docs()
    stale = [str(p.relative_to(gen.ROOT)) for p in gen.stale()]
    assert not stale, f"out of date: {stale}; run `python scripts/gen_docs.py` and commit the pages"


def test_every_antenna_has_an_example_and_a_drawing() -> None:
    from antenna_studio.core import registry

    gen = _gen_docs()
    for d in registry.all_antennas():
        assert d.key in gen.EXAMPLES, f"add {d.key} to EXAMPLES in scripts/gen_docs.py"
        if d.can_build:
            assert (gen.IMAGES / f"{d.key}.png").exists(), f"run `python scripts/gen_docs.py` to draw {d.key}"


def test_the_command_reference_shows_whole_summaries() -> None:
    page = _gen_docs().cli_page()
    assert "* `list`: List the antenna types and their extra parameters." in page
    assert "&quot;" not in page
    summaries = [line for line in page.splitlines() if line.startswith("* `") and "--" not in line]
    assert summaries and not [line for line in summaries if line.endswith("...")]
