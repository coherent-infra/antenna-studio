# Custom antennas

Any antenna that can be drawn from boxes, cylinders and flat sheets can be described in a JSON
specification and then built, solved and tuned in HFSS like a built-in type, with the same run
folder and design report.

```bash
antenna-studio spec example --out my_antenna.json   # a worked example to start from
antenna-studio spec check my_antenna.json           # every problem at once, without HFSS
antenna-studio tune my_antenna.json                 # or build / solve
```

Lengths are in mm and frequencies in GHz. Every dimension is a named variable, and coordinates
are expressions over those variables, so a tuner can change one variable and HFSS redraws
everything that depends on it.

## Top level

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Title, used for the run folder and report |
| `f0` | yes | Design frequency (GHz) |
| `band` | no | `[low, high]` (GHz) to match over a band; without it the antenna is matched at f0 |
| `targets` | no | `{"s11_db": -10, "gain_dbi": null}`: the S11 to reach, and an optional minimum peak gain |
| `materials` | no | Dielectrics: `{"fr4": {"er": 4.4, "tand": 0.02}}`, quoted at f0 (see [Materials](materials.md)) |
| `variables` | yes | Every dimension (below) |
| `objects` | yes | The geometry (below) |
| `operations` | no | `subtract` and `unite` (below) |
| `pec` | no | Names of the sheets that are conductors |
| `ports` | yes | One or two ports (below) |
| `radiation_pad_mm` | no | Air around the model; default a quarter wavelength at the lowest sweep frequency |
| `max_solves` | no | Most HFSS solves when tuning (default 20) |

## Variables

```json
"pl": {"value": 28.8, "min": 22, "max": 36, "tune": true, "freq_scaling": true,
       "description": "patch length (sets the resonance)"},
"sw": {"value": "pw + 24", "description": "substrate width"},
"k":  {"value": 0.3, "unit": ""}
```

| Field | Meaning |
|---|---|
| `value` | A number, or an expression of variables defined in the file (in any order) |
| `unit` | `"mm"` (default) or `""` for a plain number |
| `tune` | The tuner may change it. It must then be a number with `min < value < max` |
| `freq_scaling` | With `tune`: a dimension that sets the frequency (a resonant length, an overall size). These are scaled together by f_measured / f_target first; the other tuned variables are then searched for the match |
| `description` | Shown in the report |

A variable defined by an expression stays an expression in HFSS, so it follows when a tuned
variable it uses changes. Tune two to five variables: each one adds solves.

## Expressions

Numbers, variable names, `+ - * / ( )`, `pi` and `sqrt exp sin cos tan atan abs min max`.
No powers: write `x*x`.

Each expression is checked for units. A plain number added to a length is in mm (`"pw + 24"` is
24 mm wider than `pw`; Antenna Studio writes it so HFSS reads it the same way, not in metres).
A ratio of two lengths is a plain number. These are refused, with the reason: adding a length to a
plain variable, multiplying two lengths, a length inside `sin()`.

## Objects

| Type | Fields |
|---|---|
| `box` | `origin` `[x, y, z]`, `size` `[dx, dy, dz]`, `material` |
| `cylinder` | `axis` (`X`, `Y`, `Z`), `origin` (centre of the base), `radius`, `height`, `material` |
| `rectangle` | `plane` (`XY`, `YZ`, `ZX`), `origin` (a corner), `size` in plane order: XY `[dx, dy]`, YZ `[dy, dz]`, ZX `[dz, dx]` |
| `circle` | `plane`, `origin` (the centre), `radius` |
| `polyline` | `points`: 3 to 120 corners `[x, y, z]` of a flat closed outline |

Solids need a `material`: `pec`, `air`, or a name from `materials`. Sheets are conductors when
listed in `pec`; a sheet that is a port, or is cut away by `subtract`, is not. Any object may
carry `"repeat": {"count": 4, "offset": ["pitch", 0, 0]}`, which makes `Name1` to `Name4`, each
moved by the offset.

## Operations

```json
{"op": "subtract", "blank": "Ground", "tools": ["SlotCut"]},
{"op": "unite", "objects": ["Arm", "Feed"]}
```

`subtract` removes the tools from the blank (sheets from a sheet, solids from a solid). `unite`
joins touching conductor sheets, or PEC solids, into one object.

## Ports

```json
{"type": "lumped", "sheet": "Port1", "axis": "ZPos", "impedance": 50},
{"type": "wave", "sheet": "PortFace", "line": [[0, "-b/2", 0], [0, "b/2", 0]]}
```

A lumped port is a sheet between the feed conductor and its ground; `axis` is the direction of
the E field from the negative to the positive terminal. A wave port closes a waveguide; `line` is
the E-field integration line across it, and a PEC block must close the guide behind it. HFSS fixes
a port when it is created, so a tuned variable must not move a port sheet: anchor the geometry at
the feed (the check names any variable that would).

## What the tuner does

Narrowband (no `band`): the S11 dip is moved onto f0 by the `freq_scaling` variables, then the
other tuned variables are stepped for S11 at f0 below the target. With a `band`: the lower
−10 dB edge is moved onto the band's low end, and the match is improved until 90 % of the band
is below the target. A `gain_dbi` target is then checked on the final solve. The report shows
each requirement with its result.

## Example

`antenna-studio spec example` prints a 2.45 GHz inset-fed patch on FR4: substrate, ground,
patch with its inset feed, and a lumped port at the feed edge, with the patch length tuned for
the resonance and the inset depth for the match.
