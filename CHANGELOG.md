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
