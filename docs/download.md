# Download

Antenna Studio is free and open source. It needs **Ansys Electronics Desktop (AEDT) with HFSS**,
installed and licensed on the same machine (the free Ansys Student edition works). See
[Getting started](getting-started.md) for the full requirements.

## Windows installer: the desktop app

[Download the installer for Windows](https://github.com/coherent-infra/antenna-studio/releases/latest/download/antenna-studio-windows.msi){ .md-button .md-button--primary }
[Release notes](https://github.com/coherent-infra/antenna-studio/releases/latest){ .md-button }

The link always gives the newest release. The installer holds the desktop app with its own Python,
PyAEDT and the AI assistant's packages, so nothing else needs installing (it does not include the
`antenna-studio` command line: use pip for that). It adds **Antenna
Studio** to the Start menu and asks whether to install for you alone (no administrator rights
needed) or for everyone. A newer installer replaces the older version.

The installer is not signed yet, so Windows SmartScreen warns the first time: choose **More info**,
then **Run anyway**.

Earlier versions, each with its installer, are on the
[releases page](https://github.com/coherent-infra/antenna-studio/releases).

## pip: the command line, the desktop app and the Python library

On Windows or Linux, in a virtual environment:

```bash
pip install "antenna-studio[aedt,gui,ai]"
```

This gives the `antenna-studio` command, the desktop app (`antenna-studio-gui`) and the Python
library. Use pip for scripts, servers and clusters, and for AEDT 2022 R1. The package is on
[PyPI](https://pypi.org/project/antenna-studio/).

## Staying up to date

The desktop app checks at start whether a newer version is out. If one is, a banner at the top of
the window names it, with **What's new** for the release notes. In the installed app, **Download**
fetches the new installer; with pip, update with:

```bash
pip install -U antenna-studio
```

The check is one request to GitHub for the latest release. It sends nothing about you or your
designs. Turn it off on the **Settings** page (or with `check = false` under `[updates]` in
`config.toml`), and use **Check now** there to check by hand.
