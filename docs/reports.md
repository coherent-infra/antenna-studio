# Design reports

Every `solve`, `tune` and `tune-project` run writes a design report to its run folder, as
`report.html` (self-contained, for reading and printing) and `report.md` (for version control and
wikis). `antenna-studio report <run folder>` writes them again from the folder's data, for
example after an upgrade.

This page is the structure every report follows. It is fixed: sections keep their numbers and
order, and a section with nothing to show says so in one line, so reports of different antennas
can be read side by side.

## Structure

| # | Section | Contents |
|---|---|---|
| | Header | Antenna and design frequency; run name, date, Antenna Studio and AEDT versions; result status; verification status of the antenna variant |
| 1 | Summary | Two or three sentences of measured facts, then the requirements table: requirement, target, achieved, result |
| 2 | Design inputs | Antenna type, design frequency and its meaning, substrate (name, εr, tan δ, thickness), antenna parameters |
| 3 | Geometry | Top view of the final model (figure); dimensions table: name, description, synthesized, final, change |
| 4 | Performance | S11 over the sweep (figure); input impedance (figure); key figures table |
| 5 | Tuning record | Method in one paragraph; the tuned parameters (what each sets, allowed range, start, final, change); convergence (figure); every solve, one row each (collapsed in HTML) |
| 6 | Verification and limits | The variant's HFSS verification record; synthesis and model notes; modelling assumptions |
| 7 | Run record | Files, software versions, solves and run time, and the command that repeats the run |

`tune-project` reports have no geometry figure or synthesized values (the design is the user's),
and their section 2 lists the project, design, setup, port and tuned variables instead.

## Result status

| Status | Meaning |
|---|---|
| Targets met | The tuner's every requirement passed on the final solve |
| Targets not met | At least one requirement failed; the requirements table shows which |
| Not tuned | A `solve` run: measured once at the synthesized dimensions |

In the requirements table each row is `PASS`, `FAIL` or `INFO` (reported, not a requirement).
The rows are the tuner's own success rule on the final solve, so the status and the table always
agree.

## Style rules

- Typeface: Poppins throughout, in the page and in the figures (bundled, SIL Open Font License).
  Characters it lacks (Greek letters, ≤ and ≥) fall back to the system sans-serif.
- Body text is justified; table columns keep their own alignment (text left, numbers right).
- Facts only. No first person, no adjectives that grade the design ("excellent", "robust"),
  no advice that does not follow from a number in the report.
- Every quantity has its unit, in the table header when a column shares one.
- Precision: frequency 4 decimals in GHz (`2.4482 GHz`); S11 and gain 2 decimals in dB / dBi;
  lengths 3 decimals in mm; impedance 1 decimal in Ω (`48.2 + j3.1 Ω`); percentages 1 decimal.
- Negative numbers use the minus sign (`−10.00 dB`), not a hyphen.
- Dates are ISO 8601 (`2026-12-10 16:47`).
- Figures are numbered and captioned with what they show and the condition (`Figure 2. |S11|
  over the sweep; band −10 dB shaded`).
- Wording of statuses, section titles and table headers is fixed by the templates, not written per run.

## Data behind a report

A run folder holds everything a report is made from, so it can be rewritten without HFSS:

| File | Contents |
|---|---|
| `result.json` | Inputs, variables (description, synthesized and final values), tuning steps, requirements, key figures, versions |
| `s11.csv` | Frequency (GHz), \|S11\| (dB), Re Zin and Im Zin (Ω) of the final solve |
| `figures/*.png` | The report's figures |
