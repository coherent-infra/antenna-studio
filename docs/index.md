# Antenna Studio

**Design, build, tune and document antennas in Ansys HFSS, starting from a frequency and a substrate.**

Antenna Studio turns a short specification (antenna type, target frequency, substrate) into a
parametric full-wave model, solves it, tunes it until it meets its targets, and writes a report
that explains every number. It runs as a desktop app, as a command-line tool for scripts and
clusters, and as a Python library.

![The desktop app after tuning a 2.45 GHz patch on FR4 in HFSS: targets met in 3 solves](images/app-design.png)

## Start here

| If you want to | Read |
|---|---|
| Download the Windows installer or the pip package | [Download](download.md) |
| Install it and design a first antenna | [Getting started](getting-started.md) |
| Use the desktop app | [Desktop app](desktop-app.md) |
| Script runs or use a cluster | [Command reference](cli.md) and [Configuration](configuration.md) |
| See what each antenna type does and how it is tuned | [Antennas](antennas/index.md) |
| Design something that is not in the list | [Custom antennas](custom.md) and the [AI design assistant](assistant.md) |
| Use it from Python | [Python](python.md) |
| Understand a report | [Design reports](reports.md) |
| Fix a failed run | [Troubleshooting](troubleshooting.md) |

## What it does

| Step | What happens |
|---|---|
| **Synthesise** | Closed-form design equations give starting dimensions. No solver needed. |
| **Build** | A fully parametric model is drawn in HFSS: every dimension is a design variable, with ports, boundaries, adaptive setup, frequency sweep and far-field sphere. |
| **Tune** | An antenna-specific optimizer moves the right variables until resonance, match, bandwidth, axial ratio, gain or isolation meet their targets, within a solve budget. |
| **Report** | An HTML and Markdown report: requirements and verdict, inputs, geometry, tuned parameters, simulated performance, and how to repeat the run. |

## Status

Antenna Studio is in **alpha**. All 17 antenna types build, solve and tune in HFSS; 15 have been
confirmed in a real HFSS solve. The [HFSS verification](verification.md) page lists the run
behind each result, and the [roadmap](roadmap.md) says what comes next.

Antenna Studio is open source under the Apache License 2.0. Ansys, Ansys Electronics Desktop and
HFSS are trademarks of ANSYS, Inc.; this project is independent and is not affiliated with or
endorsed by ANSYS, Inc. You need your own licensed AEDT installation to build and solve models.
