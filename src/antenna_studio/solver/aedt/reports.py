"""Result plots saved in the HFSS project, so a run opened in AEDT shows them under Results.

Each plot is a report definition: AEDT draws it from the project's solutions, so the plots of a
build fill in once the design is solved in HFSS. A plot that cannot be made is logged and skipped;
plots never end a run.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from antenna_studio.core.geometry import Model
from antenna_studio.solver.aedt.render import SETUP, SPHERE, SWEEP

log = logging.getLogger(__name__)

S11 = "S11"
IMPEDANCE = "Input impedance"
SMITH = "Smith chart"
VSWR = "VSWR"
COUPLING = "Coupling S21"
PATTERN = "Gain pattern"
GAIN_3D = "Gain 3D"
GAIN_FREQ = "Boresight gain vs frequency"
TUNING = "S11 every tuning step"
CUTS = "Pattern cuts"  # a far-field sphere for full E- and H-plane circles (theta -180 to 180 deg)


def _sweep() -> str:
    return f"{SETUP} : {SWEEP}"


def _make(hfss: Any, name: str, **kwargs: Any) -> bool:
    try:
        ok = bool(hfss.post.create_report(plot_name=name, **kwargs))
    except Exception as e:  # a plot is a convenience, never a reason to fail the run
        log.warning("could not add the %s plot to the project: %s", name, e)
        return False
    if not ok:
        log.warning("could not add the %s plot to the project", name)
    return ok


def _cuts_sphere(hfss: Any) -> str:
    """The pattern-cut sphere, added if missing; the main sphere (theta 0 to 180 deg) if it cannot be."""
    try:
        if hfss.insert_infinite_sphere(
            phi_start=0, phi_stop=90, phi_step=90, theta_start=-180, theta_stop=180, theta_step=1, name=CUTS
        ):
            return CUTS
    except Exception as e:  # far fields are computed from the solution, so this needs no solve
        log.warning("could not add the pattern-cut sphere: %s", e)
    return SPHERE


def add_result_plots(hfss: Any, model: Model, tuned: Sequence[str] = ()) -> list[str]:
    """Add the standard result plots to the design; returns the names of those made.

    ``tuned`` names the variables a tuner moved: the S11 of every solved value of them goes in one
    more plot, so the tuning history can be compared in HFSS.
    """
    p = model.ports[0].name
    s11 = f"dB(S({p},{p}))"
    made: list[str] = []

    def add(name: str, **kwargs: Any) -> None:
        if _make(hfss, name, **kwargs):
            made.append(name)

    add(S11, expressions=[s11], setup_sweep_name=_sweep(), primary_sweep_variable="Freq")
    add(
        IMPEDANCE,
        expressions=[f"re(Z({p},{p}))", f"im(Z({p},{p}))"],
        setup_sweep_name=_sweep(),
        primary_sweep_variable="Freq",
    )
    add(SMITH, expressions=[f"S({p},{p})"], setup_sweep_name=_sweep(), plot_type="Smith Chart")
    add(VSWR, expressions=[f"VSWR({p})"], setup_sweep_name=_sweep(), primary_sweep_variable="Freq")
    if len(model.ports) > 1:
        q = model.ports[1].name
        add(COUPLING, expressions=[f"dB(S({q},{p}))"], setup_sweep_name=_sweep(), primary_sweep_variable="Freq")

    plan = model.plan
    if plan.far_field:
        f = f"{plan.f_adapt_ghz:.12g}GHz"
        adaptive = f"{SETUP} : LastAdaptive"
        add(
            PATTERN,
            expressions=["dB(GainTotal)"],
            setup_sweep_name=adaptive,
            report_category="Far Fields",
            context=_cuts_sphere(hfss),
            plot_type="Radiation Pattern",
            primary_sweep_variable="Theta",
            variations={"Freq": [f], "Theta": ["All"], "Phi": ["0deg", "90deg"]},
        )
        add(
            GAIN_3D,
            expressions=["dB(GainTotal)"],
            setup_sweep_name=adaptive,
            report_category="Far Fields",
            context=SPHERE,
            plot_type="3D Polar Plot",
            primary_sweep_variable="Phi",
            secondary_sweep_variable="Theta",
            variations={"Freq": [f], "Theta": ["All"], "Phi": ["All"]},
        )
        if plan.sweep_fields:
            add(
                GAIN_FREQ,
                expressions=["dB(RealizedGainTotal)"],
                setup_sweep_name=_sweep(),
                report_category="Far Fields",
                context=SPHERE,
                primary_sweep_variable="Freq",
                variations={"Freq": ["All"], "Theta": ["0deg"], "Phi": ["0deg"]},
            )

    if tuned:
        variations: dict[str, list[str]] = {"Freq": ["All"]}
        variations.update({name: ["All"] for name in tuned})
        add(TUNING, expressions=[s11], setup_sweep_name=_sweep(), primary_sweep_variable="Freq", variations=variations)

    if made:
        log.info("added result plots to the HFSS project: %s", ", ".join(made))
    return made
