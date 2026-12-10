# Antenna Studio

**Design, build, tune and document antennas in Ansys HFSS, starting from a frequency and a substrate.**

Antenna Studio turns a short specification (antenna type, target frequency, substrate) into a
parametric full-wave model, solves it, tunes it until it meets its targets, and writes a report
that explains every number. It runs as a desktop app, as a command-line tool for scripts and
clusters, and as a Python library.

> **Status: pre-alpha.** Synthesis works for all 17 antenna types. Building, solving and tuning
> in HFSS work today for the **patch, patch array, EBG patch, dipole, monopole and Yagi-Uda** (wire
> and printed); the other types follow. Which of these have been confirmed in a real HFSS solve,
> and which still need a contributor with a full licence, is on the
> [HFSS verification](docs/verification.md) page. See also the [roadmap](docs/roadmap.md).

---

## What it does

| Step | What happens |
|---|---|
| **Synthesise** | Closed-form design equations (transmission-line model, Hammerstad microstrip, Gupta slotline, Balanis horn, Kraus helix, Carrel LPDA, and others) give starting dimensions. No solver needed. |
| **Build** | A fully parametric model is drawn in HFSS: every dimension is a design variable, with ports, boundaries, adaptive setup, frequency sweep and far-field sphere. |
| **Tune** | An antenna-specific optimizer moves the right variables (inset depth, patch length, corner cut, flare rate ...) until resonance, match, bandwidth, axial ratio, gain or isolation meet their targets, within a solve budget. |
| **Report** | HTML and Markdown report: method, synthesis calculations with numbers, tuned parameters (start, final, why), simulated performance, verdict and caveats. A `run.json` records the inputs for reproducibility. |

### Antenna types

| Family | Types |
|---|---|
| Microstrip | Patch · CP patch (truncated corners) · U-slot patch · Patch array (1×2, 1×4) · 2-port MIMO · EBG / metasurface patch · Frequency-reconfigurable patch · Rectenna |
| Wire and printed | Dipole · Monopole · Yagi-Uda (free space or printed on a substrate) |
| Wideband | Band-notched UWB (BSFA) · Antipodal Vivaldi · Log-periodic dipole array |
| Aperture and slot | Microstrip-fed slot · Pyramidal horn |
| Travelling wave | Axial-mode helix |
| **Custom** | Any geometry described as a JSON specification, written by hand or with the AI design assistant |

You can also **tune your own `.aedt` project**: Antenna Studio reads its variables, guesses which
ones set resonance and match, and tunes them.

---

## Requirements

- **Ansys Electronics Desktop (AEDT) with HFSS**, installed and licensed on the same machine.
  Commercial and Student editions are detected automatically.
  - AEDT **2022 R2 or newer**: supported on Windows and Linux, graphical or headless.
  - AEDT **2022 R1**: Windows only, through the older PyAEDT API (see below).
- **Python 3.11 or newer**; 3.12+ recommended (the newest PyAEDT releases require it).
- Windows 10/11 or Linux (including HPC clusters, in headless mode).

Synthesis, previews and the specification checker work **without** AEDT.

---

## Install

> Packages are not published yet. Until the first release, install from source (see
> [Development](#development)).

```bash
# everything: solver backend, desktop app, AI assistant
pip install "antenna-studio[aedt,gui,ai]"

# headless / cluster use: no GUI
pip install "antenna-studio[aedt]"

# AEDT 2022 R1 only (Windows): the older PyAEDT API
pip install "antenna-studio[aedt-2022r1,gui]"
```

A Windows installer (no Python needed) is planned for v1.0.

Check that your AEDT installation is found:

```bash
antenna-studio doctor
```

---

## Quick start

**Desktop app**

```bash
pip install "antenna-studio[gui]"
antenna-studio gui
```

Choose an antenna, its frequency, board and parameters; the starting dimensions and a drawing of
the geometry update as you type. Build, Solve and Tune run in the background with a live log and
can be cancelled; the result links to the design report. Tune project opens your own `.aedt` file,
lists its variables to tick, and tunes a copy. Custom edits a JSON specification with a check and a
preview as you type. Assistant talks through a design with an AI model and hands the checked
specification to Custom. Runs lists every run folder, and Settings chooses the AEDT installation,
the projects folder and the assistant's provider.

**Command line**

```bash
# Starting dimensions only (no solver)
antenna-studio synth patch --f0 2.45GHz --substrate "Rogers RO4003C" --h 1.524mm

# Draw the parametric model in HFSS and leave it open
antenna-studio build patch --f0 2.45GHz --substrate FR4 --h 1.6mm --gui

# Solve once at the synthesized dimensions
antenna-studio solve patch --f0 2.45GHz --substrate FR4 --h 1.6mm

# Tune until it resonates at f0 with a good match; headless
antenna-studio tune patch --f0 2.45GHz --substrate FR4 --h 1.6mm --no-gui

# Tune your own HFSS project (on a copy; the original is never changed)
antenna-studio tune-project my_antenna.aedt --list          # designs, variables, setups, ports
antenna-studio tune-project my_antenna.aedt --f0 2.6GHz --var patch_L:freq --var inset_y
antenna-studio tune-project uwb.aedt --f0 4GHz --band 3.1:10.6 --var scale:freq --var gap=0.2:1.5
```

Any other antenna can be described in a JSON specification and built, solved and tuned the same
way ([docs/custom.md](docs/custom.md)):

```bash
antenna-studio spec example --out my_antenna.json   # a worked example
antenna-studio spec check my_antenna.json           # every problem at once, without HFSS
antenna-studio tune my_antenna.json
```

In `tune-project`, `name:freq` marks a dimension that sets the resonance (it is scaled with the
frequency); a plain `name` is a shape or match variable, searched step by step. Ranges are
`=lo:hi` in the variable's own unit (default: start value +/-30%).

Each run gets its own folder under `projects.dir` with the AEDT project, `run.log`,
`result.json` (inputs, every tuning step, requirements, final dimensions and performance),
`s11.csv` and a design report, `report.html` and `report.md`: summary and requirements, inputs,
geometry, performance, the tuning record, verification status and how to repeat the run. The
report's structure is fixed and documented in [docs/reports.md](docs/reports.md);
`antenna-studio report <run folder>` writes it again from the folder's data.

**Python**

```python
from antenna_studio import registry

patch = registry.get("patch")
dims = patch.synthesize(f0="2.45GHz", substrate="FR4", h="1.6mm")
print(dims.patch_L_mm, dims.inset_depth_mm)

model = patch.model(f0="2.45GHz", substrate="FR4", h="1.6mm")  # solver-neutral geometry
print(model.bounds())
```

*Available now: `doctor`, `list`, `substrates`, `synth`, the Python API, and `build` / `solve` /
`tune` for all 17 types (`antenna-studio list` shows which build in HFSS and which are
verified), `tune-project`, custom antennas, design reports, the AI assistant, and the desktop app's
Design, Tune project, Custom, Assistant, Runs and Settings pages. What comes next is on the [roadmap](docs/roadmap.md).*

---

## AI design assistant (optional)

The assistant talks through what you need (band, size, polarisation, gain), says what is
realistic, and writes a [custom antenna specification](docs/custom.md). Antenna Studio checks it,
sends any problems back to the assistant to fix, saves it and offers to tune it in HFSS. It works
with Anthropic (Claude), OpenAI, Google Gemini, or any OpenAI-compatible service, including a local
server: choose one and give it an API key. What you type in it is sent to the provider you choose;
nothing is sent anywhere unless you start the assistant. Details: [docs/assistant.md](docs/assistant.md).

```bash
pip install "antenna-studio[ai]"
antenna-studio assistant set-key --provider gemini   # anthropic, openai, gemini or openai-compatible
antenna-studio assistant --provider gemini
```

Keys saved with `set-key` are kept in the operating system's keychain, never in a plain file.

---

## Configuration

Settings come from (later wins): built-in defaults → `config.toml` in the user config folder →
`ANTENNA_STUDIO_*` environment variables (nested with `__`, e.g.
`ANTENNA_STUDIO_AEDT__VERSION=2024.2`) → command-line options.

| Setting | Default | Meaning |
|---|---|---|
| `aedt.version` | newest installed | e.g. `2024.2`; `antenna-studio doctor` lists what is installed |
| `aedt.root` | auto | folder containing `ansysedt`, for installs discovery cannot find (e.g. shared cluster trees) |
| `aedt.non_graphical` | `false` | headless solving (servers, clusters) |
| `projects.dir` | `~/AntennaStudio/projects` | where projects, results and reports go |
| `projects.min_free_gb` | `3` | refuse to start when the disk is nearly full |
| `reports.open_browser` | `true` | open the HTML report when a run ends |
| `assistant.provider` | `anthropic` | AI provider for the assistant: `anthropic`, `openai`, `gemini` or `openai-compatible` |
| `assistant.model` | the provider's | model id |
| `assistant.base_url` | none | endpoint address, for `openai-compatible` |

---

## Repository layout

```
src/antenna_studio/
  core/          data models, antenna contract, registry, solver-neutral geometry, results
  antennas/      one sub-package per antenna type: synthesis, model and tuning
  materials/     substrate and waveguide catalogues
  tuning/        tuners: resonance and match, wideband, notch, multi-port, aperture, your own project
  jobs/          background runs in a worker process, with events and cancel
  reporting/     design reports (HTML and Markdown) from a run folder
  custom/        custom antennas from a JSON specification
  assistant/     the optional AI design assistant (any of several AI providers), which writes specifications
  solver/        solver interface; aedt/: discovery, PyAEDT adapter, session, drawing, solving
  workflows.py   build / solve / tune / tune-project runs with their own folder, log and results
  config/        settings (TOML + environment) and per-OS folders
  cli/  gui/     command-line interface; desktop app (PySide6)
tests/           unit tests (no solver needed) and reference data
docs/            architecture, roadmap, per-antenna theory
```

---

## Development

```bash
git clone https://github.com/coherent-infra/antenna-studio.git
cd antenna-studio
uv sync --all-extras          # or: python -m venv .venv && pip install -e ".[dev]"
uv run pre-commit install
uv run pytest                 # unit tests, no AEDT needed
uv run pytest -m aedt         # integration tests, needs a licensed AEDT
```

See [CONTRIBUTING.md](CONTRIBUTING.md). New antenna types are welcome: an antenna is one
sub-package that implements `AntennaDefinition`, and third-party packages can register their own
through the `antenna_studio.antennas` entry point.

---

## Accuracy and limits

Results are full-wave simulations, not measurements. Unless an antenna's documentation says
otherwise, conductors are modelled as zero-thickness perfect conductors and substrates use
datasheet εr and tan δ at a single frequency. Expect a narrowband resonance to shift by 1–3 %
after fabrication and connector effects. Each report states the assumptions used for that run.

## License

Apache License 2.0. See [LICENSE](LICENSE).

Ansys, Ansys Electronics Desktop and HFSS are trademarks of ANSYS, Inc. This project is
independent and is not affiliated with or endorsed by ANSYS, Inc. You need your own licensed AEDT
installation to build and solve models.
