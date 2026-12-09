# Contributing

Thanks for helping. Bug reports, antenna types, validation data and docs are all welcome.

## Set up

```bash
uv sync --all-extras
uv run pre-commit install
uv run pytest            # no AEDT needed
uv run pytest -m aedt    # needs a licensed AEDT
```

## Adding an antenna

1. Copy `src/antenna_studio/antennas/patch/` to a new folder.
2. `synthesis.py`: closed-form starting dimensions. Pure Python, cite the source equations.
3. `geometry.py`: build through `SolverSession` only, never import PyAEDT here.
4. `tuning.py`: variables, targets and stopping rules on `core.tuning`.
5. `preview.py`: the drawing as a display list.
6. Unit tests for the synthesis, an `aedt` integration test for build and tune.
7. A theory page in `docs/antennas/`.

## Rules

- `core`, `antennas/*/synthesis.py` and `rendering` must not import `solver`, `gui` or `cli`.
- No module-level mutable state; pass a `RunContext`.
- Numbers carry units in their names (`_mm`, `_ghz`, `_ohm`, `_db`).
- Do not commit `.aedt` projects, results or API keys.
- Commit messages: imperative mood, one topic per commit.
