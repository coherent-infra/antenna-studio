# Architecture

A guide for contributors: how the package is layered, what an antenna type must provide, and
the rules that keep the code testable.

## Principles

1. **Works with whatever AEDT you have.** Commercial or Student, Windows or Linux, graphical or
   headless. The installation is discovered, never hard-coded.
2. **Physics is testable without a solver.** Synthesis, metrics and specification checks are
   pure Python and run in CI on every push.
3. **One antenna = one folder.** Adding an antenna does not require reading the rest of the code.
4. **No global state.** Every run carries its own context.
5. **The UI never blocks.** Building and solving run in a worker process with progress and cancel.
6. **Reproducible runs.** Every run records its inputs, versions and results next to its report.

## Stack

| Concern | Choice |
|---|---|
| Language | Python 3.10+ (3.12+ recommended: the newest PyAEDT releases need it) |
| Solver API | PyAEDT (`pyaedt` on PyPI, imported as `ansys.aedt.core`), behind an adapter; the older `pyaedt` 0.6–0.8 API for AEDT 2022 R1 |
| Data models | Pydantic v2, pydantic-settings |
| CLI | Typer |
| Desktop app | PySide6 (Qt 6) |
| Reports | Jinja2 templates, Matplotlib figures |
| AI assistant (optional) | `anthropic` SDK, API key in the OS keychain via `keyring` |
| Quality | ruff, mypy, pytest, pre-commit, GitHub Actions |
| Docs | MkDocs Material |

## Layers

```
          gui (PySide6)        cli (Typer)        python API
                 \                 |                 /
                  ------------- jobs ---------------          worker process, events, cancel
                                   |
     antennas/<type>  ──  custom  ──  reporting  ──  rendering
                \           |           /
                 ---------- core ------------                 models, registry, maths, tuning loop
                                   |
                         solver.base.SolverSession            protocol
                                   |
                         solver.aedt (PyAEDT adapter)          discovery, compat, session
```

Dependencies point down only. `core` imports nothing from `solver`, `gui` or `cli`, and only
`solver/aedt` imports PyAEDT.

## The antenna contract

```python
class AntennaDefinition(ABC):
    key: str  # "cp_patch"
    label: str  # "CP Patch"
    family: Family  # MICROSTRIP, WIRE, WIDEBAND, APERTURE, TRAVELLING_WAVE
    substrate_use: SubstrateUse  # REQUIRED (printed), OPTIONAL (printed or free space), NONE (all metal)
    ports: int
    Params: type[BaseModel]  # extra inputs (n_directors, gain_db, n_turns, f_on_ghz ...), validated

    def synthesize(self, req: DesignRequest) -> SynthesisResult: ...  # pure, available
    def build(self, s: SolverSession, syn: SynthesisResult) -> BuiltModel: ...  # roadmap
    def tuner(self, req: DesignRequest) -> Tuner: ...  # roadmap
    def preview(self, syn: SynthesisResult) -> DisplayList: ...  # roadmap
```

Built-in antennas live in `src/antenna_studio/antennas/<type>/`. Third-party packages register
their own through the `antenna_studio.antennas` entry-point group.

## AEDT support

| AEDT | Windows GUI | Windows headless | Linux headless | Python API |
|---|---|---|---|---|
| 2022 R1 | yes | yes | no | `pyaedt` 0.6–0.8 (extra `aedt-2022r1`) |
| 2022 R2 and newer | yes | yes | yes | `pyaedt` ≥ 0.18 (extra `aedt`) |
| Student editions | yes | n/a | n/a | detected automatically |

`antenna-studio doctor` reports what it finds on your machine and any incompatibility.

## Tests

- `tests/unit` needs no solver. `tests/data/synthesis_reference.json` holds reference starting
  dimensions for every antenna type; a change to a design equation must update it deliberately.
- `tests/integration` (marker `aedt`) drives a real AEDT: `pytest -m aedt`.
