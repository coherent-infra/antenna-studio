# Python

Everything the command line and the app do is available as a library.

## Starting dimensions

```python
from antenna_studio import registry

patch = registry.get("patch")
dims = patch.synthesize(f0="2.45GHz", substrate="FR4", h="1.6mm")

print(dims.patch_L_mm, dims.inset_depth_mm)  # 28.81 10.59
for name, value in dims.items():
    print(name, value)
print(dims.notes)  # remarks from the design equations, if any
```

Frequencies and lengths take units (`"2.45GHz"`, `"1.6mm"`) or plain numbers in GHz and mm.
Extra parameters are keywords: `registry.get("horn").synthesize(f0="10GHz", gain_db=18)`.

## All antenna types

```python
for antenna in registry.all_antennas():
    print(antenna.key, antenna.label, antenna.family.value, antenna.summary)
```

Each type is described on its [antenna page](antennas/index.md).

## The model

```python
model = patch.model(f0="2.45GHz", substrate="FR4", h="1.6mm")  # solver-neutral geometry
print(model.bounds())
```

The model is the geometry as named shapes and design variables, before any solver sees it.

## Running in HFSS

```python
from antenna_studio import registry
from antenna_studio.config.settings import load_settings
from antenna_studio.workflows import run

request = registry.get("patch").request(f0="2.45GHz", substrate="FR4", h="1.6mm")
result = run(request, load_settings(), mode="tune", graphical=False)

summary = result.summary()
print(summary["tuning"]["success"], summary["project"])
```

`mode` is `build`, `solve` or `tune`, as on the command line. The run writes the same folder,
log, `result.json` and report; `summary` is what `result.json` holds.

## Adding an antenna type

A new antenna type is one sub-package that implements `AntennaDefinition`: synthesis, a model and
a tuner. Third-party packages can register their own through the `antenna_studio.antennas` entry
point, without changing Antenna Studio. The [architecture](architecture.md) page and
[CONTRIBUTING.md](https://github.com/coherent-infra/antenna-studio/blob/main/CONTRIBUTING.md)
describe the contract.
