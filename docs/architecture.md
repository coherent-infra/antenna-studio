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
| Language | Python 3.11+ (3.12+ recommended: the newest PyAEDT releases need it) |
| Solver API | PyAEDT (`pyaedt` on PyPI, imported as `ansys.aedt.core`), behind an adapter; the older `pyaedt` 0.6–0.8 API for AEDT 2022 R1 |
| Data models | Pydantic v2, pydantic-settings |
| CLI | Typer |
| Desktop app | PySide6 (Qt 6) |
| Reports | Jinja2 templates, Matplotlib figures |
| AI assistant (optional) | `anthropic` SDK, API key in the OS keychain via `keyring` |
| Quality | ruff, mypy, pytest, pre-commit, GitHub Actions |
| Docs | Zensical |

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

    def synthesize(self, req: DesignRequest) -> SynthesisResult: ...  # closed-form starting dimensions
    def model(self, req: DesignRequest) -> Model: ...  # solver-neutral geometry (patch today)
    def tuner(self, req: DesignRequest, model: Model) -> Tuner: ...  # how to tune it
    def preview(self, syn: SynthesisResult) -> DisplayList: ...  # roadmap
```

## Models and tuning

An antenna does not talk to HFSS. `model()` returns a `Model` (`core/geometry.py`): named
variables in mm, boxes, cylinders, polygon and rectangle sheets whose coordinates are
expressions over those variables (`"patch_W/2 + gap"`), lumped ports, materials and a solve
plan (adaptive frequency, sweep, open-region padding). A model is plain data: it is validated,
measured and unit-tested without a solver, and `core/expr.py` evaluates its expressions safely
(arithmetic and a few math functions only, no `eval`).

`solver/aedt/render.py` draws a model in HFSS with every dimension as a design variable.
`solver/aedt/backend.py` implements the small `Solver` interface (`set_variables`, `solve`
returning S11 and input impedance) that tuners use, so tuners are tested against fake solvers
with known physics and will work unchanged with another backend.

`tuning/resonance.py` scales the resonant length by f_res / f0 and moves the matching knob. For
inset-fed patches it reads the input resistance at resonance and inverts the cavity model
R(y) = R_edge cos²(πy/L) for the inset depth directly; knobs without a closed form are stepped.
Narrowband antennas use the goal `resonance` (deepest dip within tolerance of f0); wideband ones
use `band` (S11 at f0, steered by the centre of the -10 dB band), because their deepest dip can
jump between several shallow minima. Once two solves bracket f0 the next length is interpolated
between them, so the length cannot oscillate. An optional refine stage then steps one more
variable for a figure of merit (bandwidth, or peak gain as for the EBG cell gap),
re-correcting frequency and match after every move, and keeps the best on-target state. If the
targets are not met, the best settings seen are restored and solved again.

Antennas whose targets are not a single resonance have their own tuner; every tuner offers the
same `knobs` and `run` (`tuning/base.py`). `tuning/polarisation.py` tunes the CP patch from the
axial ratio over frequency at boresight (the sweep keeps its fields, so this costs no extra
solve): the patch side moves the AR minimum onto f0, the corner cut is searched on the depth of
that minimum, and a quarter-wave transformer is set from the edge resistance at the CP point.
`tuning/slot.py` de-embeds the input impedance to where
the feed crosses the slot and sets the slot length from the resistance peak, the feed offset
from the cos² coupling law and the open stub from the reactance.
`tuning/wideband.py` (Vivaldi) scales the antenna so the lower -10 dB edge sits at f0, then
runs a coordinate search over the shape variables on the mean dB by which S11 rises above
-12 dB across the band; a trial solve that HFSS refuses counts as a rejected move.
`tuning/notch.py` (BSFA) centres the band-stop notch with the strip length, (Ls + c0) scaling as
1 / f_notch, and requires the band on both sides of the notch to be matched.

`tuning/multi.py` holds the patch variants with more than one target: the MIMO pair (port 1
tuned, the coupling to port 2 checked: the spacing moves the ports, so it is not tuned), the
rectenna (input impedance at f0 brought to the rectifier's conjugate) and the switched patch
(OFF state for f0, then the extension for the ON state; the switch is a lumped R || C whose
values are model variables, so a state change is one variable change).

`tuning/aperture.py` tunes the horn (the flare re-synthesized for a design gain until the
simulated peak gain meets the target, then the flare length for the match) and the helix (size
for frequency, matching-strip width for the match, pitch for the boresight axial ratio). The horn
is fed by a wave port at the back of its waveguide, closed behind by a PEC plug; S11 is
referenced to the TE10 mode's own impedance. Models whose ports must not move are drawn from
the feed point outwards (the LPDA from its apex, the helix from its feed point), so the size
scale can be tuned.

Model expressions follow HFSS: a plain number inside an expression that also has a length
variable is read in metres by HFSS, so offsets are model variables, and model validation
rejects plain offsets and the names HFSS predefines.

Wire rods are drawn as 12-sided prisms: AEDT's mesher crashed on a Yagi with five true curved
rods and meshed the faceted version without trouble.

`workflows.py` runs `build`, `solve` and `tune`: each run has its own folder (AEDT project,
`run.log`, `result.json`, `s11.png`), AEDT is started from that folder, and the project is saved
after every solve.

`tune-project` tunes a user's own design (`workflows.run_project`): the project is copied into
the run folder and only the copy is opened. A plain-text reader (`core/aedt_file.py`) lists its
designs, variables, setups and ports without HFSS. The run aims the chosen setup at f0, turns off
the project's own sweeps, adds one interpolating sweep, and finds the port from the design's
excitations. `tuning/project.py` scales the variables marked as frequency-setting by
f_measured / f_target, then searches the others one at a time, with steps halved when a round
finds nothing better, and restores the best state at the end.

`tuning/dual.py` extends that tuner for a band made of two resonances (the U-slot patch): the
modes are found as peaks of the input resistance and placed by Newton steps in log space, starting
from sensitivities measured in HFSS and refined by Broyden updates during the tune.

`reporting/` writes each run's design report from its folder alone (`result.json`, `s11.csv`),
so a report can be rewritten without HFSS. `data.py` turns the run into a view in which every
value is already formatted, the HTML and Markdown templates only lay it out, and `figures.py`
draws in one style. The requirements table is the tuner's own judgement: every tuner has a
`checks(result)` that restates its success rule on the final solve (`tuning/checks.py`), and the
test suite asserts on every tuner run that the checks and the verdict agree. The structure and
style rules are in [reports.md](reports.md).

`custom/` turns a JSON specification into the same solver-neutral `Model` the built-in antennas
use (`custom/build.py`), so drawing, solving, tuning and reports are shared. Expressions are
checked for units (`custom/units.py`): a plain number added to a length is rewritten as a
multiple of a 1 mm model variable, because HFSS reads plain numbers in such expressions in
metres. Variables defined by expressions stay expressions in HFSS (`Variable.expr`), so they
follow tuned variables, and `Model.cuts` holds subtractions. Tuning uses `tune-project`'s tuner.

`assistant/` is the optional AI design assistant (the `ai` extra). It is a workflow, not an
autonomous agent: each turn is one streamed request with a fixed system prompt that carries the
specification format. When a reply holds a specification, Antenna Studio checks it with
`custom.build.load` and sends any problems back for a corrected version, at most twice
(`chat.py`). Providers are backends that keep their own history (`providers.py`): Anthropic
through its SDK (Claude Opus 5.5, adaptive thinking, the system prompt cached, server-side
fallback; replies go back unchanged, thinking blocks included), Gemini through Google's SDK
(every reply part, thought signatures included, goes back unchanged), and OpenAI and any
OpenAI-compatible service through the OpenAI SDK's Chat Completions API. The desktop app's
Assistant page runs the same conversation on a worker thread. A new provider is one
`Provider` entry, or one backend class if it has no OpenAI-compatible API. Keys: one per provider in
the OS keychain (`keyring`), else the provider's environment variable.

`gui/` is the desktop app (PySide6, the `gui` extra). It is a thin layer over the same packages:
the Design page builds its form from each antenna's `Params` model, previews synthesis and the
model's geometry without HFSS (`reporting.figures`), and runs builds and tunes through
`jobs.JobRunner`, which `gui.widgets.JobBridge` polls from a Qt timer so the window never blocks.
The look is the reports' palette and the bundled Poppins (`gui/theme.py`). Tests drive it with
Qt's offscreen platform. The Tune project and Custom pages work the same way (`core.aedt_file` and
`custom.build` read their inputs without HFSS), and every page runs its job through one shared
`gui.run_panel.RunPanel`. The Custom page's guided form (`gui/spec_form.py`) edits the specification as a dict and
writes it back as JSON, so the form and the JSON view always check the same text.

`jobs/runner.py` runs any of these in a worker process (spawned, on every OS) and sends events
back over a queue: `started`, each log message, then `finished` with the run's summary, `failed`
or `cancelled`. Jobs run one at a time. Cancel is checked before each solve, so AEDT closes
cleanly; a job that does not stop within the grace period is terminated. The caller drives the
runner with `poll()`, from a GUI timer or a loop.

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
