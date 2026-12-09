# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Closed-form synthesis (starting dimensions) for 17 antenna types: patch, CP patch, U-slot patch,
  patch array, MIMO, EBG patch, reconfigurable patch, rectenna, dipole, monopole, Yagi-Uda, BSFA,
  Vivaldi, LPDA, slot, horn and helix.
- Typed `DesignRequest` / `SynthesisResult`, antenna registry with a plug-in entry point,
  substrate and waveguide catalogues.
- AEDT discovery (commercial and Student editions, Windows and Linux, explicit install folder),
  PyAEDT adapter for the current and the older API, session lifecycle.
- CLI commands `doctor`, `list`, `substrates` and `synth`; settings from TOML and environment.
- Solver-neutral antenna models (variables, shapes, ports, solve plan) with a safe expression
  evaluator, validation and bounding boxes; HFSS drawing and solving through PyAEDT.
- Patch antenna: parametric HFSS model and a resonance-and-match tuner that sets the inset depth
  from the measured input resistance.
- CLI commands `build`, `solve` and `tune`; each run writes the AEDT project, `run.log`,
  `result.json` and an S11 plot to its own folder.
- Dipole, monopole and Yagi-Uda, in free space and printed on a substrate: parametric HFSS models
  and tuners (resonant length; ground gap for the printed monopole, reflector spacing for the Yagi).
- Tuner goal `band` for wideband antennas (S11 at f0, steered by the -10 dB band centre), and a
  secant step that stops the resonant length from oscillating.
- Solver errors quote the `[error]` lines AEDT wrote during the failed solve.

### Fixed
- `--json` output is no longer mixed with PyAEDT's console messages.
- Non-graphical sessions save the project before closing it, so solved results are kept.
- AEDT installs found by folder scan or `aedt.root` now start: the session sets the installer
  variable PyAEDT looks for when it is missing.
