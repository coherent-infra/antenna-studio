# HFSS verification

Every antenna that builds in HFSS is shipped, but only some have been confirmed in a real HFSS
solve. This page says which, and how to confirm the rest.

- **verified**: built, solved and tuned in a real HFSS, meeting the antenna's targets. The table
  gives the AEDT release, the date, the case and the result.
- **unverified**: the model builds and runs, but its results have not been confirmed. The table
  says what is missing. Runs of an unverified variant log a warning, and `result.json` carries
  `"verification": {"status": "unverified", ...}`.

`antenna-studio list` shows the same status, and `antenna-studio list --json` lists it per variant.

## Why some variants are unverified

The maintainers currently test with **Ansys Electronics Desktop Student**, which caps the mesh
HFSS may solve. Large models, such as the 1x4 patch array (about 66,000 mesh elements at 2.4 GHz on
FR4), build correctly but stop with "Mesh size ... is greater than the limit for simulation in
Ansys Electronics Desktop Student". Antenna Studio reports that limit by name. The model itself is
complete: anyone with a full HFSS licence can solve it.

## Status

<!-- generated: python -m antenna_studio.verification (a test checks this table matches the code) -->
| Variant | Status | Verifying run, or what is missing |
|---|---|---|
| `patch` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.408 GHz, S11 -16.5 dB |
| `cp_patch` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, axial ratio 1.43 dB RHCP and S11 -13.5 dB at 2.400 GHz |
| `uslot_patch` | unverified | builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): probe-fed on 3.175 mm RT/duroid 5880 at 5.8 GHz, the two modes sit near 4.9-5.1 GHz and 6.4-6.9 GHz and do not close up to one band with the slot and patch dimensions (best: -31 dB at 5.0 GHz, -10 dB from 4.91 to 5.10 GHz; target 5.37-6.24 GHz). The board is 0.061 lambda0 thick; the technique is usually used at about 0.08. |
| `patch_array-1x2` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 5 solves, 2.409 GHz, S11 -20.1 dB (-17.5 dB at 2.400 GHz) |
| `patch_array-1x4` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.400 GHz, S11 -25.5 dB |
| `mimo` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, 2.403 GHz, S11 -11.0 dB, worst S21 within 3% of f0 -24.6 dB |
| `ebg_patch` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 7 solves, 2.403 GHz, S11 -17.7 dB, peak gain 3.50 -> 3.72 dBi |
| `reconfigurable` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz OFF / 1.9 GHz ON; 4 solves, OFF 2.396 GHz (S11 -10.1 dB), ON 1.902 GHz (S11 -10.9 dB) |
| `rectenna` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.45 GHz, 150 ohm || 0.18 pF rectifier; 7 solves, Zin 82.5+23.9j ohm at f0, 93.5% power transfer |
| `dipole-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 2.4 GHz; 2 solves, 2.393 GHz, S11 -16.9 dB |
| `dipole-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.389 GHz, S11 -60.6 dB |
| `monopole-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 2.4 GHz; 2 solves, 2.400 GHz, S11 -21.8 dB |
| `monopole-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 1 solve, S11 -12.4 dB at 2.4 GHz, -10 dB band 1.68-2.85 GHz |
| `yagi-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 3 directors, 2.4 GHz; 2 solves, 2.414 GHz, S11 -24.3 dB |
| `yagi-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 3 directors, 2.4 GHz; 3 solves, 2.409 GHz, S11 -15.3 dB |
| `bsfa` | unverified | builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): on FR4 1.6 mm the stubs put the notch at 5.49 GHz (S11 -1.2 dB) in 2 solves, but the UWB band around it is not matched (S11 -5 to -8 dB from 3.1 to 6.5 GHz; matched only from 6.9 GHz). The half-disc and ground need tuning for the band, which the stub tuner does not do yet. |
| `vivaldi` | unverified | builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10) but misses its targets: on FR4 1.6 mm at 2.4 GHz the synthesized flare is too small (lower -10 dB edge about 3 GHz even at 2x size), and the best shape covers about 76% of 2.4-7.2 GHz with a worst in-band point of -7.5 dB (targets 90% and -8 dB). Larger boards exceed the Student mesh limit; it needs a full licence or a wider flare in the synthesis. |
| `lpda` | verified | AEDT 2025 R2 Student, 2026-12-10: 1-2 GHz; 2 solves, 92% of the band below -10 dB from 0.90 GHz, worst in-band point -6.1 dB |
| `slot` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 6 solves, 2.423 GHz, S11 -30.6 dB (-23.8 dB at 2.400 GHz) |
| `horn` | verified | AEDT 2025 R2 Student, 2026-12-10: 10 GHz, WR-90, 15 dBi target; 2 solves, peak gain 15.37 dBi, S11 -20.3 dB at f0 |
| `helix` | unverified | builds, solves and tunes in AEDT 2025 R2 Student (2026-12-10): at 2.4 GHz with 6 turns the S11 minimum is at 2.39 GHz and the boresight axial ratio 1.5-1.9 dB, but the best S11 near f0 stays at -7.3 to -7.7 dB (target -10 dB): a plain helix is about 140 ohm, which the first-turn height alone cannot bring to 50 ohm. It needs a matching section (see the roadmap). |

## How to verify a variant

You need an HFSS licence that can solve the model (for large ones, a full licence).

1. Tune the variant at a typical case, for example:

   ```
   antenna-studio tune patch_array -p n_elements=4 --f0 2.4GHz --substrate FR4 --h 1.6mm --json > result.json
   ```

2. Check the run met its targets: `"tuning": {"success": true}` in `result.json`, and the S11 plot
   (`s11.png` in the run folder) looks like a sound antenna, not a lucky dip.
3. Open an issue with the **HFSS verification** template, attaching `result.json`, `s11.png` and
   `run.log` (remove any personal paths), and say which AEDT release and licence you used.
4. Or open a pull request: update the record in `src/antenna_studio/verification.py` and paste the
   output of `python -m antenna_studio.verification` into the table above.

A failed run is as useful as a passing one: report it the same way, with its log.
