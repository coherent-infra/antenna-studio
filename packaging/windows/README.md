# Windows installer

The Windows installer (an `.msi`) installs the Antenna Studio desktop app with its own Python, so nothing else needs to be installed first. It is built with [Briefcase](https://briefcase.readthedocs.io/); the settings are under `[tool.briefcase]` in `pyproject.toml`.

Briefcase does not compile anything. It bundles an embedded Python with the packages installed as pip installs them: the app itself, PySide6 Essentials, PyAEDT and the AI provider packages (the `gui`, `aedt` and `ai` extras). Plugin antennas and PyAEDT therefore behave as they do after `pip install "antenna-studio[gui,aedt,ai]"`.

## What it installs

| | |
|---|---|
| The app | `Antenna Studio` in the Start menu, installed for the current user (no administrator rights needed) or for all users |
| Size | about 120 MB to download, about 475 MB installed |
| Upgrades | a newer installer replaces the older version |
| Not included | the `antenna-studio` command line; install it with pip (see below) |

The command line is not part of the installer: the bundle has no `python.exe` to run it, and the installer does not change `PATH`. Install it with pip, as the [getting started guide](https://coherent-infra.github.io/antenna-studio/getting-started/) describes. AEDT 2022 R1 users also install with pip (the `aedt-2022r1` extra), because the installer bundles the current PyAEDT.

## Files here

| File | What it is |
|---|---|
| `antenna_studio_app/` | the module the installed app runs; it opens the desktop app and lets runs start as child processes of `Antenna Studio.exe` |
| `icon.ico` | the app icon |
| `make_icon.py` | draws `icon.ico` and `src/antenna_studio/assets/icons/app.png`; run it after changing the icon |

## Building it

Briefcase needs Python 3.11 or newer; uv runs it without installing it into the project:

```powershell
uv tool run --python 3.12 --from briefcase==0.4.8 briefcase create windows --no-input
```

```powershell
uv tool run --python 3.12 --from briefcase==0.4.8 briefcase build windows --no-input
```

```powershell
uv tool run --python 3.12 --from briefcase==0.4.8 briefcase package windows --adhoc-sign --no-input
```

The installer is written to `dist\`. After changing the source, `briefcase update windows` copies the new code into the existing build, which is quicker than `create`. `briefcase run windows` starts the built app with its output in the terminal, which helps when the app misbehaves only when bundled.

Briefcase downloads its tools (the WiX toolset) into a folder under `%LOCALAPPDATA%`. If packaging fails with an `msiexec` error, set `BRIEFCASE_HOME` to another folder you can write to and run the commands again.

A tag such as `v0.2.0` builds the installer in the release workflow and attaches it to that GitHub release.

## Signing

The installer is not signed (`--adhoc-sign`), so Windows SmartScreen warns the first time it runs: choose **More info**, then **Run anyway**. Signing it needs a code-signing certificate; with one installed in the certificate store, package with the certificate's thumbprint instead:

```powershell
uv tool run --python 3.12 --from briefcase==0.4.8 briefcase package windows --identity <thumbprint> --no-input
```

## Keeping it in step

`tests/unit/test_packaging.py` checks that the installer's version equals `antenna_studio.__version__`, that its `requires` list equals the `gui`, `aedt` and `ai` extras, and that the launcher and icon exist. Bump the installer version with the package version.
