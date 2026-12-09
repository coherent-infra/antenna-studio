# Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **Foundations** | Package layout, closed-form synthesis for all 17 antenna types, substrate and waveguide catalogues, AEDT discovery and PyAEDT adapter, CLI `doctor` / `list` / `substrates` / `synth` | done |
| **Build and tune** | Parametric HFSS models for every antenna, antenna-specific tuners, background job runner, CLI `build` / `tune` / `tune-project` | in progress: model layer, HFSS drawing and solving, `build` / `solve` / `tune`; patch, dipole, monopole and Yagi-Uda done |
| **Reports and custom designs** | HTML / Markdown design reports, JSON specification for custom antennas, optional AI design assistant | planned |
| **Desktop app** | PySide6 app: designer, project tuner, assistant, live job console, settings | planned |
| **1.0** | PyPI release, Windows installer, documentation site, finite-conductivity and dispersive-material options | planned |

Later: an openEMS backend, parameter sweeps and multi-objective optimisation, a web API.

Ideas and requests are welcome as GitHub issues.
