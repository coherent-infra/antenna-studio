# Troubleshooting

Start with `antenna-studio doctor`: it checks Python, PyAEDT, the AEDT installations, disk space
and running AEDT sessions, and says which installation runs will use. Each run's `run.log` in its
folder records everything the run did.

## "could not start AEDT ... An AEDT from an earlier run is still open"

An AEDT window from an earlier run is still open, and the **Student edition runs one AEDT at a
time**. Close that window, or end `ansysedt` in Task Manager, and run again.

To stop this happening, run without the window: `--no-gui`, or `aedt.non_graphical = true` in
[the configuration](configuration.md). Runs then close AEDT when they finish.

## "This model needs more mesh elements than the Ansys Student licence allows"

The Student edition caps the mesh HFSS may solve. Large models, such as the 1×4 patch array or a
big Vivaldi, can exceed it. The model is complete: solve it with a full licence, or use a smaller
variant (for example `-p n_elements=2` for the patch array).

## "HFSS reported an error while solving"

The error lines from AEDT follow the message. If they mention locked files (`.asol_priv`,
`.lock`) or "Error updating solution state", close every AEDT window, end any `ansysedt`
processes, and run again. The HFSS Message Manager in AEDT gives the full detail.

## "PyAEDT not installed"

Install the solver extra:

```bash
pip install "antenna-studio[aedt]"          # AEDT 2022 R2 or newer
pip install "antenna-studio[aedt-2022r1]"   # AEDT 2022 R1 only (Windows)
```

## AEDT is installed but not found

`doctor` looks in the standard installation folders and the variables the Ansys installer sets
(`ANSYSEM_ROOT252` for a commercial 2025 R2, `ANSYSEMSV_ROOT252` for the Student edition). For an
installation elsewhere, such as a shared cluster tree, set `aedt.root` to the folder that
contains `ansysedt`. With several installations, `aedt.version` chooses one, and
`aedt.student` chooses or refuses the Student edition.

## "Not enough disk space to run HFSS"

The disk holding the projects folder has less free space than `projects.min_free_gb` (3 GB by
default). HFSS results can be large: free some space, move `projects.dir` to another disk, or
lower the limit.

## The targets were not met

A tune stops when the targets are met or the solve budget is spent. The report's tuning record
shows every solve and what changed. Some types do not yet meet their targets in every case; the
[HFSS verification](verification.md) page says which, and why. Changing the board, the frequency
or an extra parameter, or tuning the drawn project further with `tune-project`, often helps.

## Reporting a problem

Open a [GitHub issue](https://github.com/coherent-infra/antenna-studio/issues) with the command
you ran, the output of `antenna-studio doctor`, and the end of `run.log`. Remove anything private
from them first, such as folder names that contain your user name.
