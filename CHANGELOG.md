# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.5] - 2026-12-11

### Changed
- Vivaldi: confirmed in HFSS. Each arm's outer edge now rises along a quarter ellipse over the
  first 30 % of the taper (broad arms, where the exponential outer edge left thin curved arms and
  the band near -5 dB); the ground strip at the feed is twice the feed width instead of three
  times; the feed section and the flare are longer (0.3 guided wavelength; about 2 lambda0 k by
  1.2 lambda0 k). On FR4 at 2.4 GHz the synthesized antenna meets its targets without tuning:
  S11 at most -10 dB from 1.68 to 7.92 GHz. The tuner's size range is now 0.8 to 1.15.

## [0.3.4] - 2026-12-11

### Added
- Desktop app: a guided form on the Custom page, so a custom antenna can be described without
  learning the JSON format: basics and materials, variables, shapes, cuts and joins, and ports.
  **New** starts from the worked example or a blank specification; the JSON view edits the same
  specification.

### Changed
- BSFA: confirmed in HFSS. Two half-wave strips coupled beside the feed line replace the two
  open stubs wired onto it, whose stop band was tens of percent wide and left the band around the
  notch unmatched; the feed and ground are shorter (1.6 disc radii instead of 2.7). On FR4 at
  5.5 GHz the notch lands within 0.2 % in 2 solves, and S11 is at most -10 dB from 3.1 to
  8.25 GHz outside 5.37-5.80 GHz.
- Desktop app: the window opens inside the screen's free area, centred, so its title bar is never
  hidden under a taskbar; on a small or highly scaled screen it opens maximised.
- Desktop app: a cleaner, more responsive look: a selected table row is highlighted as a whole,
  with hover, rounded cards with a soft shadow, hover and press states, styled check boxes, hand
  cursors on clickable controls, and a short fade between pages.
- Desktop app: Settings is laid out in two columns and no longer shows where the file is saved
  or how the update check works.
- Desktop app: the Design page no longer shows an HFSS-verified badge; the
  [HFSS verification](docs/verification.md) page and `antenna-studio list` still show it.

## [0.3.3] - 2026-12-11

### Changed
- U-slot patch: the probe now sits at the open end of the U, near the patch centre, and is thick
  (radius about 0.37 of the board thickness), which keeps its inductance from spoiling the band;
  the patch and U are 4.5 % wider. The recommended board is now 0.08 of a free-space wavelength
  thick, and thinner boards get a note. The tuner's feed range follows the new position.
- The U-slot patch is now verified in HFSS: on foam about 0.087 wavelength thick, at 5.8 and
  2.4 GHz, it meets its 15 % band as synthesized, with about 7.5 dBi peak gain.

## [0.3.2] - 2026-12-11

### Changed
- Helix: the first quarter turn is now a flat strip just above the ground plane, a quarter-wave
  transformer from the helix's ~140 ohm to the 50 ohm port (Kraus's practical feed). The tuner
  searches the strip's width for the match. The synthesis gives the strip's impedance, width and
  height in place of `start_gap_mm`.
- Helix tuning judges S11 and the axial ratio at f0. An axial-mode helix is broadband, so moving
  its deepest S11 dip to f0 pushed it out of axial mode; the size now moves only when the strip
  width and pitch cannot meet the targets.
- The helix is now verified in HFSS: at 2.4 and 5.8 GHz it meets its targets as synthesized,
  with about 12 dBi peak gain and S11 at or below -10 dB over most of a ±25 % sweep.

## [0.3.1] - 2026-12-11

### Added
- Result plots in the HFSS project. Every run adds S11, input impedance, a Smith chart and VSWR,
  plus a 2D gain pattern (full E- and H-plane cuts) and a 3D gain plot when the model has a far
  field, coupling for two-port models, and boresight gain over frequency when the sweep keeps
  fields. A tuned run adds "S11 every tuning step": every solved step stays in the project, so the
  tuning history can be compared in HFSS. A build's plots fill in once it is solved in HFSS.
- New-version notice: the desktop app checks GitHub at start and shows a banner when a newer
  release is out, with the installer (installed app) or the pip command. It sends nothing about
  the user; turn it off or check by hand on the Settings page (`[updates] check`).
- A download page on the documentation site, with a link that always gives the newest Windows
  installer (each release now also carries `antenna-studio-windows.msi`).

## [0.3.0] - 2026-12-11

### Added
- Material options. Conductors can be a real metal (`--conductor copper`, or silver, gold,
  aluminium, brass, or a conductivity in S/m) instead of a perfect conductor, so conductor loss
  shows in efficiency and gain. Boards can be dispersive (`--dispersive`): εr and tan δ follow
  frequency (Djordjevic–Sarkar model), and synthesis designs with the values at f0. Both are off
  by default, so earlier results do not change; set them per run, in `config.toml`
  (`[materials]`), or on the desktop app's Settings page. Reports and `result.json` state them.
- Open a run's design in HFSS: `antenna-studio open` (the newest run, or a run folder), and an
  **Open in HFSS** button on the desktop app's run panel and Runs page. AEDT starts on its own
  with the run's saved project and solved results, ready to inspect or edit, even when the run
  hid AEDT. A project another AEDT has open already is not opened twice.
- The board catalogue records where its values are quoted: 1 GHz for FR4, 10 GHz for the Rogers
  laminates.

## [0.2.0] - 2026-12-11

### Added
- Documentation site (built with Zensical, published to GitHub Pages by a new `Docs` workflow):
  getting started, the desktop app, configuration, Python use and troubleshooting, plus a command
  reference and one page per antenna type (method and references, extra parameters, a worked
  example with a drawing, tuning and HFSS status), generated from the code by
  `scripts/gen_docs.py`. A test fails while a generated page is out of date.
- Windows installer (`.msi`, built with Briefcase): the desktop app with its own Python, PyAEDT and
  the AI packages, in the Start menu, for the current user or all users. The release workflow
  attaches it to each GitHub release. It is not signed yet. The command line still installs with pip.
- An app icon, shown in the window title bar and the taskbar.

### Changed
- The `gui` extra installs PySide6 Essentials (QtCore, QtGui and QtWidgets) instead of the full
  PySide6, which is about half the size; the app uses nothing else.

### Fixed
- `antenna-studio doctor` reports the desktop app's Qt package when PySide6 Essentials is installed.
- A run whose worker process cannot be started now fails with that reason instead of showing
  "running" forever.

## [0.1.0] - 2026-12-11

First release on PyPI.

### Added
- Release workflow: a version tag publishes to PyPI through trusted publishing (no stored token);
  running it by hand publishes to TestPyPI as a dry run. `antenna-studio --version`.
- README: badges, screenshots of the desktop app, the command line and a design report, and an
  install-extras table.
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
- Patch array (1x2, 1x4) and EBG patch: HFSS models and tuners. The EBG cell gap is tuned for
  peak gain once resonance and match are on target.
- CP patch (truncated corners, quarter-wave feed) and microstrip-fed slot: HFSS models and their
  own tuners. The CP tuner reads the axial ratio over frequency at boresight and sets the patch
  side, corner cut and transformer; its targets are axial ratio <= 3 dB and S11 <= -10 dB at f0,
  the usual CP specification. The slot tuner sets slot length, feed offset and stub length from
  the impedance where the feed crosses the slot.
- Solve plans can keep fields at every sweep point, for far-field quantities over frequency.
- Vivaldi and BSFA: HFSS models and tuners. The Vivaldi tuner scales the antenna so the lower
  -10 dB edge sits at f0, then searches the flare shape for the match over f0 to 3 f0; a trial
  that HFSS refuses (the Student mesh limit, say) counts as a rejected move. The BSFA tuner
  centres the band-stop notch on f0 with the stub length and requires the band around the notch
  to be matched.
- MIMO patch pair, rectenna and frequency-reconfigurable patch: HFSS models and tuners. The MIMO
  tuner tunes port 1 and checks the port-to-port coupling around f0 (S21 <= -20 dB); the
  rectenna tuner brings the input impedance at f0 to the conjugate of the rectifier (R || Cj)
  for at least 90% power transfer; the reconfigurable patch's switch is a lumped R || C sheet
  whose values are model variables, and its tuner sets the OFF state for f0 and the extension
  for the ON state. Models can hold lumped RLC elements, and the HFSS solver reads S21.
- LPDA, pyramidal horn and axial-mode helix: HFSS models and tuners. The LPDA is scaled from a
  fixed apex so its lower -10 dB edge sits at f0; the horn's flare is re-synthesized until the
  simulated peak gain is within 0.5 dB of the target, then its length is searched for the match;
  the helix is scaled for frequency, then its first-turn height is searched for the match and its
  pitch for the boresight axial ratio. Models can hold wires along a path (round cross-section),
  wave ports, and united groups of PEC solids.
- Model validation rejects variable names HFSS predefines (such as `g0`), and plain numbers added
  to a length in an expression, which HFSS reads in metres.
- HFSS verification status per antenna variant (`antenna-studio list`, run logs, `result.json`,
  docs/verification.md): what has been confirmed in a real HFSS solve, and what still needs a
  full licence to confirm.
- Tuner refine stage (bandwidth or peak gain), peak gain read from the far field, polygons with
  holes, united conductor groups.
- The tuner follows the S11 dip nearest f0 among the deepest, not a slightly deeper one far away.
- The tuner never takes the edge of the sweep for a resonance, and keeps the resonant length
  within 0.75-1.33x of its synthesized value, so it cannot report success on a feed-line resonance.
- A solve that exceeds the Ansys Student mesh limit says so.
- Solver errors quote the `[error]` lines AEDT wrote during the failed solve.
- `antenna-studio tune-project`: tunes the variables of your own HFSS project, on a copy in its
  own run folder. Frequency-setting variables are scaled to put the resonance (or the lower band
  edge) on target, then shape variables are searched for the match at f0 or over a band.
  `--list` shows a project's designs, variables, setups and ports without starting HFSS.
- Background job runner (`antenna_studio.jobs`): builds and tunes run in a worker process with
  log events, a result summary, one job at a time, and cancel between solves.
- U-slot patch: HFSS model and tuner. Redesigned as a probe-fed patch on a thick, low-permittivity
  board (the original inset-fed design gave two unmatched modes); parameter `bw_pct` sets the band.
  A two-resonance tuner finds the modes from input-resistance peaks and places them by Newton
  steps on measured sensitivities, refined by Broyden updates. Not yet meeting its band in HFSS.
- Design reports: every `solve`, `tune` and `tune-project` run writes `report.html` (self-contained)
  and `report.md` with a fixed structure (summary and requirements, inputs, geometry, performance,
  tuning record, verification and limits, run record; see docs/reports.md), figures, and
  `s11.csv`. `antenna-studio report <run folder>` writes a report again from the folder's data.
- The Poppins typeface (SIL Open Font License) is bundled and used in reports and figures.
- Custom antennas from a JSON specification (docs/custom.md): variables (numbers or expressions),
  boxes, cylinders, rectangles, circles and polylines with repeats, subtract and unite, PEC
  sheets, lumped and wave ports, an S11 and an optional peak gain target. `antenna-studio spec
  check` lists every problem at once without HFSS; `build`, `solve` and `tune` accept the .json,
  and the run folder keeps a copy of it. Expressions are checked for units, and plain numbers
  added to lengths are written so HFSS reads them in mm.
- Models can hold derived variables (expressions of other variables) and subtractions.
- AI design assistant (optional, `pip install "antenna-studio[ai]"`): `antenna-studio assistant`
  talks through a design with an AI model and writes a custom antenna specification; Antenna
  Studio checks it, sends problems back for correction, saves it and offers to tune it. Providers:
  Anthropic (Claude), OpenAI, Google Gemini, or any OpenAI-compatible service (`--provider`, or
  `[assistant]` in the settings); `assistant providers` lists them. Keys are kept per provider in
  the system keychain (`assistant set-key --provider ...`) or read from the provider's environment
  variable.
- Desktop app (`antenna-studio gui`, the `gui` extra): Design page with a form for every antenna
  type, a live preview of the starting dimensions and geometry, and Build / Solve / Tune in the
  background with a live log, solve counter and cancel; Runs page listing every run folder with
  its result and report; Settings page for the AEDT installation, projects folder and the AI
  assistant's provider and key, saved to `config.toml`.
- Desktop app: Tune project page (open an `.aedt`, tick the variables to tune with their role and
  range, tune a copy) and Custom page (edit a JSON specification with a check and a geometry preview
  as you type, save it, and build, solve or tune it). The run panel (live log, solve counter,
  cancel, result and report) is shared by every page.
- Desktop app: Assistant page (provider, model and key; a streamed conversation on a worker
  thread; the checked specification shown beside it and opened in the Custom page).
- The assistant reaches Gemini through Google's own SDK (`google-genai`, in the `ai` extra), keeping
  Gemini's thought signatures across turns, instead of the OpenAI-compatible endpoint.
- Every tuner states its requirements as data (`checks()`), shown as the report's requirements
  table and stored in `result.json`.

### Changed
- Python 3.11 or newer is now required (3.10 reached end of life in October 2026, and Google's
  SDK needs 3.11). AEDT 2022 R1 is still covered: the `aedt-2022r1` extra resolves to PyAEDT 0.8,
  which supports Python 3.11.
- Patch array synthesis: a corporate feed whose 50 ohm element branches are whole
  half-wavelengths from each feed point, joined through 70.7 ohm quarter-wave transformers, so
  the input maps to the element impedance in closed form and the tuner sets the inset from the
  measured input. The original network sat near 18 ohm in HFSS whatever its transformer length.
  Its synthesis reference values change accordingly.

### Fixed
- The desktop app's disabled Cancel button no longer looks enabled.
- The README's development setup no longer asks for all extras at once (the two AEDT extras conflict).
- CP patch, slot and patch array: the small overlaps that join feed strips were written as plain
  numbers in HFSS expressions, which HFSS reads in metres, so the strips were drawn 100 mm too
  long (and the array's tees 100 mm out of place). They are now a model variable. The CP patch was
  re-verified, and the slot and both patch arrays now tune and verify in HFSS.
- Unit tests no longer see an AEDT installed on the machine running them.
- `--json` output is no longer mixed with PyAEDT's console messages.
- Non-graphical sessions save the project before closing it, so solved results are kept.
- AEDT installs found by folder scan or `aedt.root` now start: the session sets the installer
  variable PyAEDT looks for when it is missing.
