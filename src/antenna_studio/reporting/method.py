"""The method paragraph of a report's tuning record, one per tuner.

Each text states what the tuner changes and how it decides, in the terms of the report's tables.
Keep them factual and short: they describe the procedure, not the result.
"""

from __future__ import annotations

METHODS: dict[str, str] = {
    "ResonanceTuner": (
        "The resonant length is scaled by the ratio of measured to target frequency (a secant step once two "
        "solves are available). The matching dimension, where there is one, is set from the measured input "
        "resistance (inset depth) or stepped while S11 improves. Where a refinement variable is defined, it is "
        "then stepped for bandwidth or gain while frequency and match stay on target."
    ),
    "SlotTuner": (
        "The port impedance is de-embedded along the feed to where it crosses the slot. The slot length is "
        "scaled to put the slot resonance (the peak of the resistance there) on f0; the feed offset sets the "
        "coupled resistance to 50 Ω, a quarter-wave transformer takes up what the offset cannot, and the open "
        "stub length cancels the remaining reactance at f0."
    ),
    "CpTuner": (
        "Each solve reads the boresight axial ratio over the sweep. The patch side is scaled to put the "
        "axial-ratio minimum on f0; the corner cut is searched on the depth of that minimum; the quarter-wave "
        "transformer moves towards the impedance that matches the patch edge resistance at the "
        "circular-polarisation point."
    ),
    "ShapeTuner": (
        "The whole antenna is scaled so the lower −10 dB edge lands on f0, then each shape variable is "
        "stepped up and down in turn, keeping a step only if it lowers the S11 excess over the target band."
    ),
    "NotchTuner": (
        "The stub length is scaled by the ratio of measured to target notch frequency until the notch is "
        "centred on f0; the band either side of the notch is then checked against the S11 target."
    ),
    "ProjectTuner": (
        "Variables marked as frequency-setting are scaled together by the ratio of measured to target "
        "frequency. The other variables are stepped up and down one at a time, keeping a step only if it "
        "improves the objective; the steps halve when a round finds no improvement. The best state is "
        "solved again at the end."
    ),
    "DualResonanceTuner": (
        "The two resonances are located as peaks of the input resistance and placed inside the band by "
        "Newton steps on their measured sensitivities to the slot and patch dimensions, refined after every "
        "solve. The feed position and slot width are then stepped to improve the match over the band."
    ),
    "HornTuner": (
        "The flare is re-synthesized for a design gain corrected by the difference between simulated and "
        "target peak gain, then the flare length is adjusted for the match at f0."
    ),
    "HelixTuner": (
        "The helix starts at a one-wavelength circumference. The width of the matching strip (the flat "
        "first quarter turn) is searched for S11 at f0, then the pitch for the boresight axial ratio at "
        "f0; the size moves only if both targets are still missed."
    ),
    "IsolatedPairTuner": (
        "Both elements are tuned together for resonance and match as for a single patch; the coupling "
        "between the ports (S21) near f0 is then read and judged against the isolation target."
    ),
    "ConjugateTuner": (
        "The patch length and inset depth are moved by Newton steps (finite-difference Jacobian, limited "
        "step) to bring the input impedance to the conjugate of the rectifier impedance; success is judged "
        "on the power transferred to the rectifier."
    ),
    "SwitchedTuner": (
        "With the switch OFF the patch is tuned for resonance and match at f0; with the switch ON the "
        "extension length is set by a secant search for the ON frequency. The OFF state is solved again "
        "after each change, since the extension also loads it."
    ),
}


def method_text(tuner: str) -> str:
    return METHODS.get(tuner, "")
