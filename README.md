<div align="center">

# Antenna Studio

**Design, build, tune and document antennas in Ansys HFSS, starting from a frequency and a substrate.**

[![PyPI](https://img.shields.io/pypi/v/antenna-studio?color=1f5f8b)](https://pypi.org/project/antenna-studio/)
[![Python](https://img.shields.io/pypi/pyversions/antenna-studio?color=1f5f8b)](https://pypi.org/project/antenna-studio/)
[![CI](https://github.com/coherent-infra/antenna-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/coherent-infra/antenna-studio/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-1f5f8b)](https://github.com/coherent-infra/antenna-studio/blob/main/LICENSE)
[![Ansys HFSS](https://img.shields.io/badge/Ansys%20HFSS-AEDT%202022%20R1%2B-e8a33d)](https://github.com/coherent-infra/antenna-studio/blob/main/docs/verification.md)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-555555)](#requirements)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

[Install](#install) · [Quick start](#quick-start) · [Antenna types](#antenna-types) · [Design reports](#design-reports) · [AI assistant](#ai-design-assistant-optional) · [Documentation](https://coherent-infra.github.io/antenna-studio/) · [Roadmap](https://github.com/coherent-infra/antenna-studio/blob/main/docs/roadmap.md)

<img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/app-design.png" alt="The Antenna Studio desktop app: a 2.45 GHz patch on FR4, tuned in HFSS until it met its targets in three solves" width="900">

<sub>A 2.45 GHz inset-fed patch on FR4, tuned in HFSS from the desktop app: targets met in 3 solves, S11 −16.8 dB.</sub>

</div>

---

Antenna Studio turns a short specification (antenna type, target frequency, substrate) into a
parametric full-wave model, solves it, tunes it until it meets its targets, and writes a report
that explains every number. It runs as a desktop app, as a command-line tool for scripts and
clusters, and as a Python library.

- **17 antenna types**, from patches and arrays to horns, helices and Vivaldis, each with its own
  closed-form synthesis, parametric HFSS model and tuner.
- **Tuning that knows the antenna**: it moves the variables that matter (patch length, inset
  depth, corner cut, flare rate ...) until resonance, match, bandwidth, axial ratio or isolation
  meet their targets, within a solve budget.
- **Your own projects**: point it at an existing `.aedt` file, tick the variables, and it tunes a
  copy.
- **Any other geometry** as a JSON specification, written by hand or with an AI assistant.
- **Reports that explain the design**: requirements, synthesis, tuning record and simulated
  performance, in HTML and Markdown.

> **Status: alpha.** All 17 types build, solve and tune in HFSS. 15 have been confirmed in a real
> HFSS solve; the BSFA and Vivaldi tune but do not yet meet their targets.
> The [HFSS verification](https://github.com/coherent-infra/antenna-studio/blob/main/docs/verification.md)
> page gives the run behind each result.

## Contents

- [How it works](#how-it-works)
- [Antenna types](#antenna-types)
- [Requirements](#requirements)
- [Install](#install)
- [Quick start](#quick-start): desktop app, command line, Python
- [Design reports](#design-reports)
- [Custom antennas](#custom-antennas)
- [AI design assistant](#ai-design-assistant-optional)
- [Configuration](#configuration)
- [Development](#development)
- [Accuracy and limits](#accuracy-and-limits)
- [License](#license)

## How it works

| Step | What happens |
|---|---|
| **Synthesise** | Closed-form design equations (transmission-line model, Hammerstad microstrip, Gupta slotline, Balanis horn, Kraus helix, Carrel LPDA, and others) give starting dimensions. No solver needed. |
| **Build** | A fully parametric model is drawn in HFSS: every dimension is a design variable, with ports, boundaries, adaptive setup, frequency sweep and far-field sphere. |
| **Tune** | An antenna-specific optimizer moves the right variables until the targets are met, and records every step. |
| **Report** | An HTML and Markdown report: requirements and verdict, inputs, geometry, tuned parameters, simulated performance, and how to repeat the run. `result.json` keeps the inputs and every tuning step. |

## Antenna types

| Family | Types |
|---|---|
| Microstrip | Patch · CP patch (truncated corners) · U-slot patch · Patch array (1×2, 1×4) · 2-port MIMO · EBG / metasurface patch · Frequency-reconfigurable patch · Rectenna |
| Wire and printed | Dipole · Monopole · Yagi-Uda (free space or printed on a substrate) |
| Wideband | Band-notched UWB (BSFA) · Antipodal Vivaldi · Log-periodic dipole array |
| Aperture and slot | Microstrip-fed slot · Pyramidal horn |
| Travelling wave | Axial-mode helix |
| **Custom** | Any geometry, described in a guided form, as a JSON specification, or with the AI design assistant |

`antenna-studio list` shows each type, its extra parameters and whether it is HFSS-verified.

## Requirements

- **Ansys Electronics Desktop (AEDT) with HFSS**, installed and licensed on the same machine.
  Commercial and Student editions are detected automatically.
  - AEDT **2022 R2 or newer**: Windows and Linux, graphical or headless.
  - AEDT **2022 R1**: Windows only, through the older PyAEDT API (see [Install](#install)).
- **Python 3.11 or newer**; 3.12+ recommended (the newest PyAEDT releases require it).
- Windows 10/11 or Linux, including HPC clusters in headless mode.

Synthesis, previews, reports and the specification checker work **without** AEDT.

## Install

```bash
# everything: solver backend, desktop app, AI assistant
pip install "antenna-studio[aedt,gui,ai]"

# headless or cluster use: no desktop app
pip install "antenna-studio[aedt]"

# AEDT 2022 R1 only (Windows): the older PyAEDT API
pip install "antenna-studio[aedt-2022r1,gui]"
```

Then check that your AEDT installation is found:

```bash
antenna-studio doctor
```

| Extra | Adds |
|---|---|
| `aedt` | PyAEDT, to build and solve in HFSS (AEDT 2022 R2 or newer) |
| `aedt-2022r1` | the older PyAEDT for AEDT 2022 R1; do not combine with `aedt` |
| `gui` | the desktop app (PySide6 Essentials) |
| `ai` | the AI design assistant (Anthropic, OpenAI and Google SDKs, keychain storage) |

**Windows installer.** To use only the desktop app, download the
[latest installer](https://github.com/coherent-infra/antenna-studio/releases/latest/download/antenna-studio-windows.msi)
(or see the [download page](https://coherent-infra.github.io/antenna-studio/download/)) and run it: it brings its own Python, PyAEDT and AI packages and
adds Antenna Studio to the Start menu. It is not signed yet, so SmartScreen asks first: choose
**More info**, then **Run anyway**. The `antenna-studio` command line is not included; install it
with pip as above. AEDT 2022 R1 needs the pip install.

## Quick start

### Desktop app

```bash
antenna-studio gui
```

| Page | What it does |
|---|---|
| **Design** | Choose an antenna, its frequency, board and parameters; the starting dimensions and a drawing update as you type. Build, Solve and Tune run in the background with a live log and can be cancelled. |
| **Tune project** | Open your own `.aedt` file, tick the variables to tune, and tune a copy. |
| **Custom** | Describe your own antenna in a guided form (or as JSON), checked and previewed as you go. |
| **Assistant** | Talk through a design with an AI model; the checked specification opens in Custom. |
| **Runs** | Every run folder, with its result and report. |
| **Settings** | AEDT installation, projects folder, the assistant's provider. |

<table>
  <tr>
    <td width="50%"><img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/app-custom.png" alt="Custom page: a guided form for your own antenna, with a live check and preview"></td>
    <td width="50%"><img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/app-assistant.png" alt="Assistant page: a conversation that ends in a checked specification"></td>
  </tr>
  <tr>
    <td align="center"><sub>Custom: a specification checked and previewed as you type</sub></td>
    <td align="center"><sub>Assistant: the agreed design becomes a checked specification (example conversation)</sub></td>
  </tr>
</table>

### Command line

<img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/cli.png" alt="antenna-studio synth and list in a terminal" width="720">

```bash
# Starting dimensions only (no solver)
antenna-studio synth patch --f0 2.45GHz --substrate "Rogers RO4003C" --h 1.524mm

# Draw the parametric model in HFSS and leave it open
antenna-studio build patch --f0 2.45GHz --substrate FR4 --h 1.6mm --gui

# Solve once at the synthesized dimensions
antenna-studio solve patch --f0 2.45GHz --substrate FR4 --h 1.6mm

# Tune until it resonates at f0 with a good match; headless
antenna-studio tune patch --f0 2.45GHz --substrate FR4 --h 1.6mm --no-gui
antenna-studio open                                          # open the newest run in HFSS, with its result plots

# Tune your own HFSS project (on a copy; the original is never changed)
antenna-studio tune-project my_antenna.aedt --list          # designs, variables, setups, ports
antenna-studio tune-project my_antenna.aedt --f0 2.6GHz --var patch_L:freq --var inset_y
antenna-studio tune-project uwb.aedt --f0 4GHz --band 3.1:10.6 --var scale:freq --var gap=0.2:1.5
```

In `tune-project`, `name:freq` marks a dimension that sets the resonance (it is scaled with the
frequency); a plain `name` is a shape or match variable, searched step by step. Ranges are
`=lo:hi` in the variable's own unit (default: start value ±30 %).

### Python

```python
from antenna_studio import registry

patch = registry.get("patch")
dims = patch.synthesize(f0="2.45GHz", substrate="FR4", h="1.6mm")
print(dims.patch_L_mm, dims.inset_depth_mm)  # 28.81 10.59

model = patch.model(f0="2.45GHz", substrate="FR4", h="1.6mm")  # solver-neutral geometry
print(model.bounds())
```

## Design reports

Every run gets its own folder under `projects.dir`, holding:
- the AEDT project and `run.log`;
- `result.json`: inputs, every tuning step, requirements, final dimensions and performance;
- `s11.csv`;
- the report, `report.html` and `report.md`.

The report covers the summary and requirements, inputs, geometry, performance, the tuning record,
verification status and how to repeat the run. Its structure is fixed and documented in
[docs/reports.md](https://github.com/coherent-infra/antenna-studio/blob/main/docs/reports.md).
`antenna-studio report <run folder>` writes it again from the folder's data.

<table>
  <tr>
    <td width="58%"><img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/report.png" alt="Top of a design report: summary and requirements, both passed"></td>
    <td width="42%"><img src="https://raw.githubusercontent.com/coherent-infra/antenna-studio/main/docs/images/s11.png" alt="Simulated S11 of the tuned patch, -16.8 dB at 2.459 GHz"></td>
  </tr>
  <tr>
    <td align="center"><sub>Summary and requirements</sub></td>
    <td align="center"><sub>Simulated S11 from the same run</sub></td>
  </tr>
</table>

## Custom antennas

Any other antenna can be described in a JSON specification (variables, shapes, materials,
ports, and which variables to tune) and built, solved and tuned the same way. The format is in
[docs/custom.md](https://github.com/coherent-infra/antenna-studio/blob/main/docs/custom.md).

```bash
antenna-studio spec example --out my_antenna.json   # a worked example
antenna-studio spec check my_antenna.json           # every problem at once, without HFSS
antenna-studio tune my_antenna.json
```

## AI design assistant (optional)

The assistant talks through what you need (band, size, polarisation, gain), says what is
realistic, and writes a [custom antenna specification](https://github.com/coherent-infra/antenna-studio/blob/main/docs/custom.md).
Antenna Studio checks it, sends any problems back to the assistant to fix, and offers to tune it
in HFSS.

- **Providers:** Anthropic (Claude), OpenAI, Google Gemini, or any OpenAI-compatible service,
  including a local server. Choose one and give it an API key.
- **Privacy:** what you type is sent to the provider you choose, and nothing is sent anywhere
  unless you use the assistant.
- **Keys:** keys saved with `set-key` are kept in the operating system's keychain, never in a plain
  file.

```bash
antenna-studio assistant set-key --provider gemini   # anthropic, openai, gemini or openai-compatible
antenna-studio assistant --provider gemini
```

Details: [docs/assistant.md](https://github.com/coherent-infra/antenna-studio/blob/main/docs/assistant.md).

## Configuration

Settings come from (later wins): built-in defaults → `config.toml` in the user config folder →
`ANTENNA_STUDIO_*` environment variables (nested with `__`, e.g.
`ANTENNA_STUDIO_AEDT__VERSION=2024.2`) → command-line options. The desktop app's Settings page
writes the same file.

| Setting | Default | Meaning |
|---|---|---|
| `aedt.version` | newest installed | e.g. `2024.2`; `antenna-studio doctor` lists what is installed |
| `aedt.root` | auto | folder containing `ansysedt`, for installs discovery cannot find (e.g. shared cluster trees) |
| `aedt.non_graphical` | `false` | headless solving (servers, clusters) |
| `projects.dir` | `~/AntennaStudio/projects` | where projects, results and reports go |
| `projects.min_free_gb` | `3` | refuse to start when the disk is nearly full |
| `reports.open_browser` | `true` | open the HTML report when a run ends |
| `materials.conductor` | `pec` | `pec` (lossless), `copper`, `silver`, `gold`, `aluminium`, `brass` or a conductivity in S/m |
| `materials.dispersive` | `false` | board εr and tan δ follow frequency (Djordjevic–Sarkar model) |
| `assistant.provider` | `anthropic` | `anthropic`, `openai`, `gemini` or `openai-compatible` |
| `assistant.model` | the provider's | model id |
| `assistant.base_url` | none | endpoint address, for `openai-compatible` |

## Development

```bash
git clone https://github.com/coherent-infra/antenna-studio.git
cd antenna-studio
uv sync --extra dev --extra aedt --extra gui --extra ai   # or: pip install -e ".[dev,aedt,gui,ai]"
uv run pre-commit install
uv run pytest                 # unit tests, no AEDT needed
uv run pytest -m aedt         # integration tests, needs a licensed AEDT
```

<details>
<summary>Repository layout</summary>

```
src/antenna_studio/
  core/          data models, antenna contract, registry, solver-neutral geometry, results
  antennas/      one sub-package per antenna type: synthesis, model and tuning
  materials/     substrate and waveguide catalogues
  tuning/        tuners: resonance and match, wideband, notch, multi-port, aperture, your own project
  jobs/          background runs in a worker process, with events and cancel
  reporting/     design reports (HTML and Markdown) from a run folder
  custom/        custom antennas from a JSON specification
  assistant/     the optional AI design assistant (several providers), which writes specifications
  solver/        solver interface; aedt/: discovery, PyAEDT adapter, session, drawing, solving
  workflows.py   build / solve / tune / tune-project runs with their own folder, log and results
  config/        settings (TOML + environment) and per-OS folders
  cli/  gui/     command-line interface; desktop app (PySide6)
tests/           unit tests (no solver needed) and reference data
docs/            architecture, roadmap, per-antenna theory
```

</details>

Contributions are welcome; see
[CONTRIBUTING.md](https://github.com/coherent-infra/antenna-studio/blob/main/CONTRIBUTING.md). A new
antenna type is one sub-package that implements `AntennaDefinition`, and third-party packages can
register their own through the `antenna_studio.antennas` entry point. Ideas and bug reports go in
[GitHub issues](https://github.com/coherent-infra/antenna-studio/issues).

## Accuracy and limits

Results are full-wave simulations, not measurements. Unless an antenna's documentation says
otherwise:
- conductors are modelled as zero-thickness perfect conductors;
- substrates use datasheet εr and tan δ at a single frequency.

Expect a narrowband resonance to shift by 1–3 % after fabrication and connector effects. Each
report states the assumptions used for that run.

## License

Apache License 2.0. See [LICENSE](https://github.com/coherent-infra/antenna-studio/blob/main/LICENSE).

Ansys, Ansys Electronics Desktop and HFSS are trademarks of ANSYS, Inc. This project is
independent and is not affiliated with or endorsed by ANSYS, Inc. You need your own licensed AEDT
installation to build and solve models.
