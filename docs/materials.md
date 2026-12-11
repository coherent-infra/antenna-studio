# Materials

By default every conductor is a perfect electric conductor and every board keeps the same εr and
tan δ at all frequencies. That is the usual first design model, and it is what every result
before these options used. Two options make the materials closer to a real board. Both are off
by default.

| Option | Command line | `config.toml` | Desktop app |
|---|---|---|---|
| Conductor metal | `--conductor copper` | `materials.conductor = "copper"` | Settings, Materials, Conductors |
| Dispersive board | `--dispersive` | `materials.dispersive = true` | Settings, Materials, the check box |

The command-line options apply to one run and override the settings (`--conductor pec` and
`--no-dispersive` turn them off for one run). Each run's report and `result.json` state which
materials it used, and the report's repeat command includes the options.

## Conductors

`--conductor` takes `pec` (lossless, the default), a metal, or a conductivity in S/m:

| Metal | Conductivity (S/m) |
|---|---|
| `copper` | 5.8 × 10⁷ |
| `silver` | 6.3 × 10⁷ |
| `gold` | 4.1 × 10⁷ |
| `aluminium` (`aluminum`) | 3.8 × 10⁷ |
| `brass` | 1.5 × 10⁷ |

These are the bulk values of the pure metals. Plated, rough or oxidised copper conducts less: give
a number instead, such as `--conductor 3.5e7`.

In HFSS:

- conductor sheets (patches, ground planes, strips) get a finite-conductivity boundary on both
  sides instead of a perfect-E boundary;
- metal solids and wires (rods, horn walls, helix wire) are made of a metal material of that
  conductivity instead of `pec`.

Surface roughness and the metal's thickness are not modelled. A real metal adds conductor loss:
efficiency and gain fall a little, and the resonance hardly moves.

## Dispersive boards

A board's εr and tan δ are quoted at one frequency, but they change with frequency. FR4 is about
4.4 at 1 GHz and nearer 4.3 at 6 GHz. With `--dispersive`, the board follows the
Djordjevic–Sarkar ("wideband Debye") model, the one HFSS offers for circuit boards:

- the catalogue records where its values are quoted: 1 GHz for FR4, 10 GHz for the Rogers
  laminates. Values you give yourself (`--er`, `--tand`, or a custom board) are taken as quoted
  at the design frequency;
- synthesis designs with the board's εr and tan δ at f0, and says so in a note;
- HFSS gets εr and the loss as functions of frequency, so the whole sweep sees the right values;
- a fast sweep becomes an interpolating one, because a fast sweep extrapolates from one solved
  frequency and does not follow a material that changes with frequency. Runs take a little longer.

A lossless board (tan δ = 0) does not disperse in this model. Free-space antennas have no board,
so the option changes nothing for them.

`antenna-studio synth` takes `--dispersive` as well, to show the dimensions for the board at f0.

## What they change: an example

The 2.45 GHz inset-fed patch on 1.6 mm FR4, solved once at its synthesized dimensions
(`antenna-studio solve patch --f0 2.45GHz --substrate FR4 --h 1.6mm`, AEDT 2025 R2):

| Materials | Resonance | Minimum S11 | Peak gain |
|---|---|---|---|
| perfect conductor, constant FR4 | 2.409 GHz | −10.3 dB | 3.26 dBi |
| `--conductor copper` | 2.407 GHz | −10.1 dB | 3.09 dBi |
| `--conductor copper --dispersive` | 2.409 GHz | −9.9 dB | 3.04 dBi |

Copper costs about 0.2 dB of gain and barely moves the resonance. With `--dispersive`, the board
is εr 4.35 at 2.45 GHz instead of 4.4: synthesis makes the patch slightly longer to suit, so the
resonance stays where it was. Tuning then brings each one to f0 as usual.

## Custom specifications

The options apply to [custom specifications](custom.md) too: the conductors of the `pec` list and
`pec` solids become the chosen metal, and with `--dispersive` each lossy material of `materials`
follows the model, taken as quoted at the specification's `f0`.

## From Python

```python
from antenna_studio import registry

patch = registry.get("patch")
request = patch.request(f0="2.45GHz", substrate="FR4", h="1.6mm", conductor="copper", dispersive=True)
model = patch.model(request)  # model.conductor and the board's dispersive material are set
```
