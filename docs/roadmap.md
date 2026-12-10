# Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **Foundations** | Package layout, closed-form synthesis for all 17 antenna types, substrate and waveguide catalogues, AEDT discovery and PyAEDT adapter, CLI `doctor` / `list` / `substrates` / `synth` | done |
| **Build and tune** | Parametric HFSS models for every antenna, antenna-specific tuners, background job runner, CLI `build` / `tune` / `tune-project` | in progress: model layer, HFSS drawing and solving, `build` / `solve` / `tune`; every type but the U-slot patch builds and tunes; Vivaldi, BSFA and helix tune but do not yet meet their targets; `tune-project` and the background job runner done; U-slot redesign next |
| **Reports and custom designs** | HTML / Markdown design reports, JSON specification for custom antennas, optional AI design assistant | planned |
| **Desktop app** | PySide6 app: designer, project tuner, assistant, live job console, settings | planned |
| **1.0** | PyPI release, Windows installer, documentation site, finite-conductivity and dispersive-material options | planned |

Known design work: the U-slot patch as synthesized (inset-fed, on a thin board) gives two separate,
poorly matched modes in HFSS rather than one wide band. It will be redesigned as a probe-fed patch
on a thick, low-permittivity board, the arrangement the U-slot technique relies on, before it is
built. The Vivaldi tunes but its synthesized flare is too small for FR4: even at twice the size its
band starts near 3 GHz for a 2.4 GHz design, and larger boards exceed the Ansys Student mesh
limit, so the synthesis needs a wider flare (or a full licence to confirm). The BSFA's stubs
place the notch correctly, but the UWB band around it is not matched yet; the half-disc and
ground need their own tuning. The helix reaches its frequency and axial ratio but not the match (about -7.5 dB): a plain helix
is about 140 ohm, so it needs a matching section, such as a tapered first turn or a quarter-wave
strip at the feed. The CP patch's match is -10 to -13 dB; a reactance-cancelling feed
would improve it. Variants that build but are not yet confirmed in HFSS are listed on the [HFSS verification](verification.md)
page.

Later: an openEMS backend, parameter sweeps and multi-objective optimisation, a web API.

Ideas and requests are welcome as GitHub issues.
