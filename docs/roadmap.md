# Roadmap

| Milestone | Scope | Status |
|---|---|---|
| **Foundations** | Package layout, closed-form synthesis for all 17 antenna types, substrate and waveguide catalogues, AEDT discovery and PyAEDT adapter, CLI `doctor` / `list` / `substrates` / `synth` | done |
| **Build and tune** | Parametric HFSS models for every antenna, antenna-specific tuners, background job runner, CLI `build` / `tune` / `tune-project` | in progress: model layer, HFSS drawing and solving, `build` / `solve` / `tune`; patch, CP patch, EBG patch, dipole, monopole and Yagi-Uda done; patch array and slot built, not yet tuning |
| **Reports and custom designs** | HTML / Markdown design reports, JSON specification for custom antennas, optional AI design assistant | planned |
| **Desktop app** | PySide6 app: designer, project tuner, assistant, live job console, settings | planned |
| **1.0** | PyPI release, Windows installer, documentation site, finite-conductivity and dispersive-material options | planned |

Known design work: the U-slot patch as synthesized (inset-fed, on a thin board) gives two separate,
poorly matched modes in HFSS rather than one wide band. It will be redesigned as a probe-fed patch
on a thick, low-permittivity board, the arrangement the U-slot technique relies on, before it is
built. The patch array's corporate feed builds and solves but does not tune yet: HFSS shows a
feed-network resonance and a poorly matched patch resonance (details on the
[HFSS verification](verification.md) page); its feed needs rework, ideally with a contributor who
can also solve the 1x4 on a full licence. The slot antenna builds and solves but does not tune yet:
its feed offset cannot bring the resistance down to 50 ohm on FR4, and the transformer step
relies on an ideal-line de-embedding of the crossing impedance that HFSS does not follow. A
better reference (for example a port de-embedded to the crossing in HFSS itself) would fix this,
and would also allow a reactance-cancelling line for the CP patch, whose match is -10 to -13 dB. Variants that build but are not yet confirmed in HFSS (for example the 1x4 patch array,
too large for the Ansys Student licence) are listed on the [HFSS verification](verification.md)
page.

Later: an openEMS backend, parameter sweeps and multi-objective optimisation, a web API.

Ideas and requests are welcome as GitHub issues.
