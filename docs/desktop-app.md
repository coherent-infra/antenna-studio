# Desktop app

```bash
pip install "antenna-studio[gui]"
antenna-studio gui
```

The app has six pages, listed on the left. Runs started from it work exactly like the command
line: each gets its own folder, log, results and report.

## Design

![Design page after a tune: targets met in 3 solves](images/app-design.png)

Choose an antenna, its design frequency, the board and any extra parameters. The starting
dimensions and a drawing of the geometry update as you type. Which antennas have been confirmed
in HFSS is listed on the [HFSS verification](verification.md) page.

- **Build** draws the model in HFSS. **Solve** draws and solves it once. **Tune** solves and
  adjusts it until it meets its targets.
- Runs go in the background, with a live log and the current solve. **Cancel** stops a run
  cleanly.
- When a run ends, the result line gives S11, the −10 dB band and the number of solves, and
  **Open report** and **Open folder** open its results, and **Open in HFSS** opens the design in
  the AEDT desktop, with its solved results, to look at it or edit it further.

## Tune project

Open your own `.aedt` file. The page lists its designs, setups, ports and variables; tick the
variables to tune, mark which one sets the resonance, and set the target frequency or band.
Antenna Studio tunes a copy: the original file is never changed.

## Custom

![Custom page: the guided form, with the shapes of an inset-fed patch](images/app-custom.png)

Describe your own antenna in a guided form, without writing JSON: **Basics** (name, frequency,
targets, board materials), **Variables** (every dimension, which ones to tune and their ranges),
**Shapes** (boxes, cylinders, rectangles, circles and outlines, each with its own fields),
**Cuts and joins**, and **Ports**. **New** starts from the worked example or a blank
specification. The **JSON** view shows the same [specification](custom.md) as text, for those who
prefer to write it; both views edit the same file.

It is checked and drawn as you go, and the table lists the variables that will be tuned, with
their roles and ranges. **Open**, **Save** and **Save as** work on JSON files; **Build**, **Solve**
and **Tune** run the specification in HFSS.

## Assistant

![Assistant page: the agreed design becomes a checked specification (example conversation)](images/app-assistant.png)

Talk through a design with an AI model (see [AI design assistant](assistant.md)). Choose the
provider and model, save a key, and describe what you need. When a reply holds a specification,
Antenna Studio checks it and sends any problems back to be fixed; the panel on the right shows
the checked specification, and **Open in Custom** opens it on the Custom page, unsaved, to
review, save and tune.

What you type is sent to the provider you chose; nothing is sent until you press Send.

## Runs

Every run in the projects folder, newest first: date, design, frequency, mode, result, S11 at f0
and folder. Open a run's report, its folder, or its design in HFSS (**Open in HFSS**) from here.

## Settings

The AEDT installations found and the one to use, whether to run AEDT without its window, the
projects folder, whether to open the report when a run ends, the materials (the conductors' metal
and whether the board is dispersive, see [Materials](materials.md)), whether to check for a new
version at start (with **Check now**, see [Download](download.md)), and the assistant's provider
and API key, in two columns. They are saved to the same `config.toml` the command line reads
(see [Configuration](configuration.md)).
