# Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **Foundations** | Package layout, closed-form synthesis for all 17 antenna types, substrate and waveguide catalogues, AEDT discovery and PyAEDT adapter, CLI `doctor` / `list` / `substrates` / `synth` | done |
| **Build and tune** | Parametric HFSS models for every antenna, antenna-specific tuners, background job runner, CLI `build` / `tune` / `tune-project` | in progress: model layer, HFSS drawing and solving, `build` / `solve` / `tune`; every type builds and tunes; Vivaldi, BSFA, helix and U-slot patch tune but do not yet meet their targets; `tune-project` and the background job runner done |
| **Reports and custom designs** | HTML / Markdown design reports, JSON specification for custom antennas, optional AI design assistant | done |
| **Desktop app** | PySide6 app: designer, project tuner, assistant, live job console, settings | done: designer with live preview, background runs with live log and cancel, project tuner, custom specifications, assistant, run history and settings |
| **1.0** | PyPI release, Windows installer, documentation site, finite-conductivity and dispersive-material options | in progress: released to PyPI; documentation site and Windows installer (0.2.0) done; material options and opening designs in HFSS (0.3.0), result plots in HFSS, a new-version notice and a download page (0.3.1) done; 1.0.0 next, after some use of 0.3.x |

Known design work: the U-slot patch is now probe-fed on a thick, low-permittivity board and is
tuned by placing its two modes together (Newton steps on measured sensitivities), but on 3.175 mm
RT/duroid 5880 at 5.8 GHz its modes stay near 0.86 f0 and 1.12 f0 and do not merge into one band.
It needs a parametric study of the slot and feed, and probably a thicker board (about 0.08
wavelength, on foam), to confirm. The Vivaldi tunes but its synthesized flare is too small for FR4: even at twice the size its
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
