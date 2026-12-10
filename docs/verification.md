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
| `cp_patch` | verified | AEDT 2025 R2 Student, 2026-12-10: FR4 1.6 mm, 2.4 GHz; 2 solves, axial ratio 0.45 dB RHCP and S11 -11.8 dB at 2.400 GHz |
| `patch_array-1x2` | unverified | builds and solves in AEDT 2025 R2 Student (2026-12-09) but does not tune yet: at 2.4 GHz on FR4 1.6 mm the patches resonate near f0 but match poorly (S11 about -4.7 dB there), and the deepest dip is a feed-network resonance near 1.8 GHz, which the tuner refuses to chase. The feed network needs work (see the roadmap). |
| `patch_array-1x4` | unverified | builds in HFSS; solving it needs more mesh (about 66,000 elements at 2.4 GHz on FR4) than the Ansys Student licence allows, so it needs a full licence. It shares the 1x2's feed design, which does not tune yet. |
| `ebg_patch` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 7 solves, 2.403 GHz, S11 -17.7 dB, peak gain 3.50 -> 3.72 dBi |
| `dipole-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 2.4 GHz; 2 solves, 2.393 GHz, S11 -16.9 dB |
| `dipole-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 3 solves, 2.389 GHz, S11 -60.6 dB |
| `monopole-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 2.4 GHz; 2 solves, 2.400 GHz, S11 -21.8 dB |
| `monopole-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 2.4 GHz; 1 solve, S11 -12.4 dB at 2.4 GHz, -10 dB band 1.68-2.85 GHz |
| `yagi-wire` | verified | AEDT 2025 R2 Student, 2026-12-09: 3 directors, 2.4 GHz; 2 solves, 2.414 GHz, S11 -24.3 dB |
| `yagi-printed` | verified | AEDT 2025 R2 Student, 2026-12-09: FR4 1.6 mm, 3 directors, 2.4 GHz; 3 solves, 2.409 GHz, S11 -15.3 dB |
| `slot` | unverified | builds and solves in AEDT 2025 R2 Student (2026-12-10) but does not tune yet: on FR4 1.6 mm at 2.4 GHz the slot resonates at f0 and the stub cancels the reactance, but the feed offset runs out at about 150 ohm, and the transformer step diverges because the crossing impedance is de-embedded with an ideal-line model (best: S11 -14 dB at 2.58 GHz). See the roadmap. |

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
