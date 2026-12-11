# Getting started

## What you need

- **Ansys Electronics Desktop (AEDT) with HFSS**, installed and licensed on the same machine.
  Commercial and Student editions are found automatically.
    - AEDT **2022 R2 or newer**: Windows and Linux, graphical or headless.
    - AEDT **2022 R1**: Windows only, through the older PyAEDT API.
- **Python 3.11 or newer**; 3.12 or newer is recommended, because the newest PyAEDT releases need it.
- Windows 10 or 11, or Linux (including HPC clusters, in headless mode).

Synthesis, previews, reports and the specification checker work without AEDT, so you can try
Antenna Studio before installing HFSS.

## Install

### Windows installer: the desktop app only

Download the installer from the [Download](download.md) page and run it. It
installs the desktop app with its own Python, PyAEDT and the AI assistant's packages, adds
**Antenna Studio** to the Start menu, and asks whether to install for you alone (no administrator
rights needed) or for everyone. A newer installer replaces the older version.

The installer is not signed yet, so Windows SmartScreen warns the first time: choose **More info**,
then **Run anyway**.

It does not include the `antenna-studio` command line, and it bundles the current PyAEDT, so
AEDT 2022 R1 is not supported through it. For either, install with pip as below.

### With pip: the command line, the desktop app, or both

Create a virtual environment, then install Antenna Studio with the parts you need:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux: source .venv/bin/activate
pip install "antenna-studio[aedt,gui,ai]"
```

| Extra | Adds |
|---|---|
| `aedt` | PyAEDT, to build and solve in HFSS (AEDT 2022 R2 or newer) |
| `aedt-2022r1` | the older PyAEDT, for AEDT 2022 R1 only; do not combine with `aedt` |
| `gui` | the desktop app |
| `ai` | the AI design assistant |

On a cluster or a server, `pip install "antenna-studio[aedt]"` is enough.

## Check the installation

```bash
antenna-studio doctor
```

`doctor` checks Python, PyAEDT, every AEDT installation it finds (and which one it will use), the
free disk space for your projects folder, and whether an AEDT is already running. Fix anything
marked `FAIL` before the first HFSS run; [Troubleshooting](troubleshooting.md) covers the usual
causes.

## A first design, without HFSS

```bash
antenna-studio synth patch --f0 2.45GHz --substrate FR4 --h 1.6mm
```

This prints the starting dimensions of an inset-fed patch from its design equations: no solver
is involved. `antenna-studio list` shows every antenna type, and `antenna-studio substrates` the
board catalogue (any other board: `--substrate Custom --er 3.0 --tand 0.001 --h 0.8mm`).

## Tune it in HFSS

```bash
antenna-studio tune patch --f0 2.45GHz --substrate FR4 --h 1.6mm
```

Antenna Studio draws the parametric model, solves it, adjusts the patch length and inset depth,
and solves again until the resonance is on 2.45 GHz with S11 below the target. A run like this
takes a few minutes and a few solves. When it ends, the design report opens in your browser.

Add `--no-gui` to run AEDT without its window, or use `build` (draw only) or `solve` (draw and
solve once) instead of `tune`.

## Or use the desktop app

```bash
antenna-studio gui
```

Choose **Patch**, set the frequency and the board, and press **Tune**. The [Desktop
app](desktop-app.md) page walks through every page.

## Where results go

Every run gets its own folder under the projects folder (`~/AntennaStudio/projects` by default;
see [Configuration](configuration.md)):

| File | What it holds |
|---|---|
| `<run>.aedt` | the HFSS project, with every dimension as a design variable |
| `run.log` | everything the run did, solve by solve |
| `result.json` | inputs, every tuning step, requirements, final dimensions and performance |
| `s11.csv` | the simulated S11 |
| `report.html`, `report.md` | the [design report](reports.md) |

To look at the design in HFSS, or carry on editing it there, open the run's project in the AEDT
desktop:

```bash
antenna-studio open              # the newest run
antenna-studio open <run folder> # any run
```

AEDT opens on its own, with the solved results, whether or not the run showed its window. The
desktop app has an **Open in HFSS** button for the same thing. Changes you save there stay in that
run's project.

The project holds ready-made plots under **Results** in HFSS's Project Manager: S11, input
impedance, a Smith chart, VSWR, the gain pattern (E- and H-plane) and a 3D gain plot. After a
tune, **S11 every tuning step** shows every step the tuner solved, labelled with its dimensions.
A build's plots fill in once you solve it in HFSS.

## Next steps

- [Antennas](antennas/index.md): what each type does, how it is designed and tuned.
- [Tune your own project](cli.md#antenna-studio-tune-project): point Antenna Studio at an
  existing `.aedt` file.
- [Custom antennas](custom.md): any other geometry, as a JSON specification.
