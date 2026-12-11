"""Command-line interface.

antenna-studio doctor        check Python, PyAEDT and the AEDT installations
antenna-studio list          antenna types
antenna-studio substrates    substrate catalogue
antenna-studio synth ...     starting dimensions (no solver)
antenna-studio build ...     draw the antenna in HFSS
antenna-studio solve ...     draw and solve once
antenna-studio tune ...      draw, then iterate solves until the antenna meets its targets
antenna-studio tune-project  tune the variables of your own HFSS project (on a copy)
antenna-studio report DIR    write a run folder's design report again (HTML and Markdown)
antenna-studio spec ...      custom antennas: `spec check FILE`, `spec example`; then build/solve/tune FILE.json
antenna-studio assistant     talk through a design with an AI model (optional "ai" extra)
antenna-studio gui           the desktop app (optional "gui" extra)
"""

from __future__ import annotations

import contextlib
import json
import platform
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as dist_version
from pathlib import Path
from typing import Annotated, Any

import typer

import antenna_studio
from antenna_studio import verification
from antenna_studio.config.settings import load_settings
from antenna_studio.core import registry
from antenna_studio.core.antenna import SubstrateUse
from antenna_studio.core.errors import AntennaStudioError
from antenna_studio.materials import substrates as substrate_catalogue
from antenna_studio.solver.aedt import compat, discovery
from antenna_studio.utils.system import disk_status, running_aedt_pids

app = typer.Typer(
    name="antenna-studio",
    help="Synthesise, build, tune and document antennas in Ansys HFSS.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)

ConfigOpt = Annotated[Path | None, typer.Option("--config", help="config.toml to use instead of the user one")]
JsonOpt = Annotated[bool, typer.Option("--json", help="machine-readable output")]


def _table(rows: list[list[str]], header: list[str]) -> str:
    widths = [max(len(str(r[i])) for r in [header, *rows]) for i in range(len(header))]
    line = lambda r: "  ".join(str(c).ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()  # noqa: E731
    return "\n".join([line(header), line(["-" * w for w in widths]), *(line(r) for r in rows)])


def _fail(msg: str) -> typer.Exit:
    typer.secho(f"Error: {msg}", fg=typer.colors.RED, err=True)
    return typer.Exit(code=1)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(antenna_studio.__version__)
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool, typer.Option("--version", help="Print the version and exit.", callback=_print_version, is_eager=True)
    ] = False,
) -> None:
    """Synthesise, build, tune and document antennas in Ansys HFSS."""


@app.command("version")
def version_cmd() -> None:
    """Print the version."""
    typer.echo(antenna_studio.__version__)


@app.command("list")
def list_cmd(as_json: JsonOpt = False) -> None:
    """List the antenna types and their extra parameters."""
    items: list[dict[str, Any]] = []
    for d in registry.all_antennas():
        params = {
            name: (f.description or "") + ("" if f.is_required() else f" [default {f.default}]")
            for name, f in d.Params.model_fields.items()
        }
        items.append(
            {
                "key": d.key,
                "label": d.label,
                "family": d.family.value,
                "substrate": d.substrate_use.value,
                "ports": d.ports,
                "hfss_model": d.can_build,
                "hfss_variants": {v: verification.lookup(v).status for v in d.variants()},
                "f0": d.f0_meaning,
                "params": params,
            }
        )
    if as_json:
        typer.echo(json.dumps(items, indent=2))
        return
    rows = [
        [
            i["key"],
            i["label"],
            i["family"],
            i["substrate"],
            _hfss_cell(i["hfss_variants"]),
            ", ".join(i["params"]) or "-",
        ]
        for i in items
    ]
    typer.echo(_table(rows, ["key", "name", "family", "substrate", "HFSS", "extra parameters"]))
    typer.echo("\nHFSS: 'verified' = built, solved and tuned in a real HFSS; 'unverified' = builds, results not yet")
    typer.echo("confirmed (see docs/verification.md); '-' = not built in HFSS yet.")


def _hfss_cell(variants: dict[str, str]) -> str:
    if not variants:
        return "-"
    done = sum(s == "verified" for s in variants.values())
    if done == len(variants):
        return "verified"
    return "unverified" if done == 0 else f"{done}/{len(variants)} verified"


@app.command("substrates")
def substrates_cmd() -> None:
    """List the substrate catalogue."""
    rows = [
        [s.name, f"{s.er:g}", f"{s.tand:g}", ", ".join(f"{t:g}" for t in s.common_thicknesses_mm)]
        for s in substrate_catalogue.CATALOGUE.values()
    ]
    typer.echo(_table(rows, ["name", "er", "tan d", "common thicknesses (mm)"]))
    typer.echo("\nAny other board: --substrate Custom --er <value> --tand <value>.")


def _parse_param(text: str) -> tuple[str, float | int]:
    if "=" not in text:
        raise typer.BadParameter(f"expected name=value, got {text!r}")
    name, value = (s.strip() for s in text.split("=", 1))
    try:
        number: float | int = int(value)
    except ValueError:
        try:
            number = float(value)
        except ValueError:
            from antenna_studio.core.units import to_ghz

            number = to_ghz(value)  # allow f_on_ghz=2.4GHz
    return name, number


@app.command("synth")
def synth_cmd(
    antenna: Annotated[str, typer.Argument(help="antenna key or name, see `antenna-studio list`")],
    f0: Annotated[str, typer.Option(help="design frequency, e.g. 2.45GHz")],
    substrate: Annotated[str | None, typer.Option(help="catalogue name or Custom; omit for free space")] = None,
    h: Annotated[str | None, typer.Option(help="substrate thickness, e.g. 1.6mm")] = None,
    er: Annotated[float | None, typer.Option(help="relative permittivity (overrides the catalogue)")] = None,
    tand: Annotated[float | None, typer.Option(help="loss tangent (overrides the catalogue)")] = None,
    param: Annotated[
        list[str] | None, typer.Option("--param", "-p", help="extra parameter name=value (repeatable)")
    ] = None,
    dispersive: Annotated[
        bool | None,
        typer.Option("--dispersive/--no-dispersive", help="board er and tand follow frequency (default: settings)"),
    ] = None,
    config: ConfigOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Starting dimensions from closed-form design equations. No solver needed."""
    try:
        d = registry.get(antenna)
        extras = dict(_parse_param(p) for p in (param or []))
        if dispersive is None:
            dispersive = load_settings(config).materials.dispersive
        res = d.synthesize(f0=f0, substrate=substrate, h=h, er=er, tand=tand, dispersive=dispersive, **extras)
    except (AntennaStudioError, ValueError) as e:
        raise _fail(str(e)) from None
    if as_json:
        typer.echo(json.dumps({"antenna": res.antenna, "values": res.quantities, "notes": list(res.notes)}, indent=2))
        return
    typer.secho(f"{d.label} - f0 = {f0} ({d.f0_meaning})", bold=True)
    typer.echo(_table([[k, f"{v:.6g}"] for k, v in res.items()], ["quantity", "value"]))
    for n in res.notes:
        typer.secho(f"note: {n}", fg=typer.colors.YELLOW)
    if d.substrate_use is SubstrateUse.OPTIONAL and substrate is None:
        typer.echo("(free-space version; pass --substrate and --h for the printed one)")


# ------------------------------------------------------------------ HFSS runs
AntennaArg = Annotated[
    str, typer.Argument(help="antenna key or name (see `antenna-studio list`), or a custom specification .json")
]
F0Opt = Annotated[str | None, typer.Option(help="design frequency, e.g. 2.45GHz (not for a .json specification)")]
SubOpt = Annotated[str | None, typer.Option(help="catalogue name or Custom; omit for free space")]
HOpt = Annotated[str | None, typer.Option(help="substrate thickness, e.g. 1.6mm")]
ErOpt = Annotated[float | None, typer.Option(help="relative permittivity (overrides the catalogue)")]
TandOpt = Annotated[float | None, typer.Option(help="loss tangent (overrides the catalogue)")]
ParamOpt = Annotated[list[str] | None, typer.Option("--param", "-p", help="extra parameter name=value (repeatable)")]
OutOpt = Annotated[Path | None, typer.Option("--out", help="projects folder for this run (default: settings)")]
GuiOpt = Annotated[
    bool | None, typer.Option("--gui/--no-gui", help="show the AEDT window (default: setting aedt.non_graphical)")
]
CoresOpt = Annotated[int | None, typer.Option(help="CPU cores for the solver (default: AEDT's choice)")]
ConductorOpt = Annotated[
    str | None,
    typer.Option(help="pec, copper, silver, gold, aluminium, brass or a conductivity in S/m (default: settings)"),
]
DispersiveOpt = Annotated[
    bool | None,
    typer.Option("--dispersive/--no-dispersive", help="board er and tand follow frequency (default: settings)"),
]


def _run(
    mode: str,
    antenna: str,
    f0: str | None,
    substrate: str | None,
    h: str | None,
    er: float | None,
    tand: float | None,
    param: list[str] | None,
    out: Path | None,
    gui: bool | None,
    cores: int | None,
    config: Path | None,
    as_json: bool,
    conductor: str | None = None,
    dispersive: bool | None = None,
) -> None:
    import logging

    from antenna_studio import workflows

    overrides: dict[str, Any] = {"projects": {"dir": out}} if out else {}
    custom = antenna.lower().endswith(".json")
    try:
        if conductor is not None or dispersive is not None:
            from antenna_studio.materials.conductors import normalise

            opts = {"conductor": None if conductor is None else normalise(conductor), "dispersive": dispersive}
            overrides["materials"] = {k: v for k, v in opts.items() if v is not None}
        settings = load_settings(config, **overrides)
        mats = settings.materials
        if custom:
            options = (("--f0", f0), ("--substrate", substrate), ("--h", h), ("--er", er), ("--tand", tand))
            given = [n for n, v in (*options, ("--param", param)) if v]
            if given:
                raise ValueError(f"{', '.join(given)} cannot be used with a specification; set them in the .json")
            if not Path(antenna).is_file():
                raise ValueError(f"specification not found: {antenna}")
        else:
            if f0 is None:
                raise ValueError("--f0 is required, e.g. --f0 2.45GHz")
            d = registry.get(antenna)
            extras = dict(_parse_param(p) for p in (param or []))
            request = d.request(
                f0=f0, substrate=substrate, h=h, er=er, tand=tand,
                conductor=mats.conductor, dispersive=mats.dispersive, **extras,
            )  # fmt: skip
    except (AntennaStudioError, ValueError) as e:
        raise _fail(str(e)) from None
    pkg = logging.getLogger(workflows.PKG_LOGGER)
    handler: logging.Handler | None = None
    if not as_json:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        pkg.addHandler(handler)
        pkg.setLevel(logging.INFO)
    try:
        # --json promises machine-readable stdout: PyAEDT prints to stdout, so send it to stderr
        with contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext():
            result: Any = (
                workflows.run_custom(antenna, settings, mode=mode, graphical=gui, cores=cores)
                if custom
                else workflows.run(request, settings, mode=mode, graphical=gui, cores=cores)
            )
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    finally:
        if handler is not None:
            pkg.removeHandler(handler)
    summary = result.summary()
    if as_json:
        typer.echo(json.dumps(summary, indent=2))
        return
    typer.echo()
    label, f0_ghz = summary["label"], summary["f0_ghz"]
    typer.secho(f"{label} at {f0_ghz:g} GHz: {mode} finished in {summary['elapsed_s']:.0f} s", bold=True)
    res = summary.get("result")
    if res:
        band = res["band_10db_ghz"]
        typer.echo(f"  resonance      {res['f_res_ghz']:.4f} GHz")
        typer.echo(f"  S11 minimum    {res['s11_min_db']:.2f} dB   (at {f0_ghz:g} GHz: {res['s11_at_f0_db']:.2f} dB)")
        typer.echo(
            "  -10 dB band    "
            + (f"{band[0]:.4f}-{band[1]:.4f} GHz ({(band[1] - band[0]) * 1e3:.0f} MHz)" if band else "not reached")
        )
    tune = summary.get("tuning")
    if tune:
        colour = typer.colors.GREEN if tune["success"] else typer.colors.YELLOW
        typer.secho(f"  tuning         {tune['message']} ({tune['solves']} solves)", fg=colour)
        for k, v in tune["final_values_mm"].items():
            typer.echo(f"  {k:<14} {summary['start_values_mm'][k]:.3f} -> {v:.3f} mm")
    typer.echo(f"  project        {summary['project']}")
    typer.echo(f"  results        {result.ctx.out_dir}")
    typer.echo(f"  open in HFSS   antenna-studio open {_quote(str(result.ctx.out_dir))}")


@app.command("build")
def build_cmd(
    antenna: AntennaArg, f0: F0Opt = None, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, conductor: ConductorOpt = None, dispersive: DispersiveOpt = None,
    out: OutOpt = None, gui: GuiOpt = None, config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna in HFSS with ports, open region, far-field sphere and frequency sweep."""
    _run("build", antenna, f0, substrate, h, er, tand, param, out, gui, None, config, as_json, conductor, dispersive)


@app.command("solve")
def solve_cmd(
    antenna: AntennaArg, f0: F0Opt = None, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, conductor: ConductorOpt = None, dispersive: DispersiveOpt = None,
    out: OutOpt = None, gui: GuiOpt = None, cores: CoresOpt = None, config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna at its synthesized dimensions and solve it once."""
    _run("solve", antenna, f0, substrate, h, er, tand, param, out, gui, cores, config, as_json, conductor, dispersive)


@app.command("tune")
def tune_cmd(
    antenna: AntennaArg, f0: F0Opt = None, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, conductor: ConductorOpt = None, dispersive: DispersiveOpt = None,
    out: OutOpt = None, gui: GuiOpt = None, cores: CoresOpt = None, config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna, then solve and adjust it until it resonates at f0 with a good match."""
    _run("tune", antenna, f0, substrate, h, er, tand, param, out, gui, cores, config, as_json, conductor, dispersive)


def _parse_var(text: str) -> Any:
    """``name``, ``name:freq`` or ``name:shape``, optionally ``=lo:hi`` in the variable's own unit."""
    from antenna_studio.workflows import TunedVarSpec

    head, _, rng = text.partition("=")
    name, _, role = head.partition(":")
    role = role.strip().lower() or "shape"
    if not name.strip() or role not in ("freq", "frequency", "shape"):
        raise ValueError(f"--var {text!r}: use name, name:freq or name:shape, optionally =lo:hi")
    lo = hi = None
    if rng:
        a, sep, b = rng.partition(":")
        try:
            lo, hi = float(a), float(b)
        except ValueError:
            raise ValueError(f"--var {text!r}: the range must be two numbers, e.g. =20:30") from None
        if not sep or lo >= hi:
            raise ValueError(f"--var {text!r}: the range must be low:high")
    return TunedVarSpec(name.strip(), role != "shape", lo, hi)


@app.command("tune-project")
def tune_project_cmd(
    project: Annotated[Path, typer.Argument(help="your HFSS project (.aedt); it is copied, never changed")],
    f0: Annotated[str | None, typer.Option(help="design frequency, e.g. 2.45GHz")] = None,
    var: Annotated[
        list[str] | None,
        typer.Option(
            "--var",
            "-v",
            help="variable to tune: name:freq (sets the resonance) or name (shape/match), optionally "
            "=lo:hi in its unit; repeatable",
        ),
    ] = None,
    band: Annotated[str | None, typer.Option(help="band to match, e.g. 2.4:2.5 (GHz); default: f0 only")] = None,
    design: Annotated[str | None, typer.Option(help="design name (default: the first)")] = None,
    setup: Annotated[str | None, typer.Option(help="solution setup (default: the first)")] = None,
    port: Annotated[str | None, typer.Option(help="port name (default: found from the design)")] = None,
    target_db: Annotated[float, typer.Option("--target-db", help="S11 target in dB")] = -10.0,
    max_solves: Annotated[int, typer.Option(help="most HFSS solves")] = 20,
    keep_adaptive: Annotated[
        bool, typer.Option("--keep-adaptive", help="keep the setup's adaptive frequency instead of f0")
    ] = False,
    list_only: Annotated[bool, typer.Option("--list", help="list what the project holds, then stop")] = False,
    out: OutOpt = None, gui: GuiOpt = None, cores: CoresOpt = None, config: ConfigOpt = None,
    as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Tune design variables of your own HFSS project for S11 at f0 or over a band."""
    import logging

    from antenna_studio import workflows
    from antenna_studio.core.aedt_file import read_project
    from antenna_studio.core.units import to_ghz

    if list_only:
        try:
            info = read_project(project)
        except OSError as e:
            raise _fail(str(e)) from None
        data = {
            "project_variables": info.variables,
            "designs": [
                {"name": d.name, "solution": d.solution, "setups": d.setups, "ports": d.ports, "variables": d.variables}
                for d in info.designs
            ],
        }
        if as_json:
            typer.echo(json.dumps(data, indent=2))
            return
        for d in info.designs:
            typer.secho(f"design {d.name} ({d.solution})", bold=True)
            typer.echo(f"  setups: {', '.join(d.setups) or 'none'}   ports: {', '.join(d.ports) or 'none'}")
            typer.echo(
                _table([[k, v] for k, v in d.variables.items()], ["variable", "value"])
                if d.variables
                else "  no variables"
            )
        if info.variables:
            typer.echo(_table([[k, v] for k, v in info.variables.items()], ["project variable", "value"]))
        return
    overrides: dict[str, Any] = {"projects": {"dir": out}} if out else {}
    try:
        if f0 is None:
            raise ValueError("--f0 is required (or use --list to see what the project holds)")
        band_ghz = None
        if band:
            lo, sep, hi = band.partition(":")
            if not sep:
                raise ValueError("--band must be low:high, e.g. 2.4:2.5")
            band_ghz = (to_ghz(lo), to_ghz(hi))
        settings = load_settings(config, **overrides)
        q = workflows.ProjectRequest(
            path=project,
            f0_ghz=to_ghz(f0),
            variables=tuple(_parse_var(v) for v in (var or [])),
            design=design,
            setup=setup,
            port=port,
            band_ghz=band_ghz,
            target_db=target_db,
            max_solves=max_solves,
            keep_adaptive=keep_adaptive,
        )
    except (AntennaStudioError, ValueError) as e:
        raise _fail(str(e)) from None
    pkg = logging.getLogger(workflows.PKG_LOGGER)
    handler: logging.Handler | None = None
    if not as_json:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        pkg.addHandler(handler)
        pkg.setLevel(logging.INFO)
    try:
        with contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext():
            result = workflows.run_project(q, settings, graphical=gui, cores=cores)
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    finally:
        if handler is not None:
            pkg.removeHandler(handler)
    summary = result.summary()
    if as_json:
        typer.echo(json.dumps(summary, indent=2))
        return
    typer.echo()
    typer.secho(f"{project.name} ({result.design}): tune-project finished in {summary['elapsed_s']:.0f} s", bold=True)
    res = summary.get("result")
    if res:
        typer.echo(f"  S11 minimum    {res['s11_min_db']:.2f} dB at {res['f_res_ghz']:.4f} GHz")
        typer.echo(f"  S11 at f0      {res['s11_at_f0_db']:.2f} dB")
    t = summary.get("tuning")
    if t:
        typer.secho(f"  tuning         {t['message']}", fg=typer.colors.GREEN if t["success"] else typer.colors.YELLOW)
        for k, v in t["final_values"].items():
            typer.echo(f"  {k:<14} {summary['start_values'][k]} -> {v}")
    typer.echo(f"  tuned copy     {summary['project']}")
    typer.echo(f"  results        {result.ctx.out_dir}")


spec_app = typer.Typer(help="Custom antennas from a JSON specification (format: docs/custom.md).", no_args_is_help=True)
app.add_typer(spec_app, name="spec")


@spec_app.command("check")
def spec_check_cmd(spec: Annotated[Path, typer.Argument(help="specification .json")], as_json: JsonOpt = False) -> None:
    """Check a specification without HFSS: every problem at once, then what would be built and tuned."""
    from antenna_studio.custom.build import SpecError, load
    from antenna_studio.custom.units import UNIT_VAR

    try:
        design = load(spec)
    except SpecError as e:
        if as_json:
            typer.echo(json.dumps({"ok": False, "problems": e.problems}, indent=2, ensure_ascii=False))
            raise typer.Exit(code=1) from None
        typer.secho(f"{spec.name}: {len(e.problems)} problem(s)", fg=typer.colors.RED, err=True)
        for problem in e.problems:
            typer.echo(f"  - {problem}", err=True)
        raise typer.Exit(code=1) from None
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    s, m = design.spec, design.model
    tuned = {k: v for k, v in s.variables.items() if v.tune}
    if as_json:
        out = {
            "ok": True,
            "name": s.name,
            "f0_ghz": s.f0,
            "band_ghz": list(s.band) if s.band else None,
            "variables": len([v for v in m.variables if v.name != UNIT_VAR]),
            "objects": len(m.shapes),
            "ports": [p.name for p in m.ports],
            "tuned": {k: {"min": v.min, "max": v.max, "frequency": v.freq_scaling} for k, v in tuned.items()},
            "warnings": design.warnings,
        }
        typer.echo(json.dumps(out, indent=2, ensure_ascii=False))
        return
    typer.secho(f"{s.name}: specification OK", fg=typer.colors.GREEN, bold=True)
    band = f", band {s.band[0]:g}-{s.band[1]:g} GHz" if s.band else ""
    typer.echo(f"  design frequency {s.f0:g} GHz{band}; S11 target {s.targets.s11_db:g} dB")
    typer.echo(f"  {len(m.shapes)} objects, {len(m.ports)} port(s), {len(m.cuts)} cut(s), {len(m.merge)} union(s)")
    plan = m.plan
    typer.echo(
        f"  sweep {plan.sweep_start_ghz:.4g}-{plan.sweep_stop_ghz:.4g} GHz, {plan.sweep_points} points "
        f"({plan.sweep_type})"
    )
    if tuned:
        rows = [
            [k, "frequency" if v.freq_scaling else "shape", f"{v.min:g}-{v.max:g}", f"{v.value:g}"]
            for k, v in tuned.items()
        ]
        typer.echo(_table(rows, ["tuned", "role", "range", "start"]))
    for w in design.warnings:
        typer.secho(f"  note: {w}", fg=typer.colors.YELLOW)


@spec_app.command("example")
def spec_example_cmd(
    out: Annotated[Path | None, typer.Option("--out", help="write it to this file instead of printing it")] = None,
) -> None:
    """The worked example: a 2.45 GHz inset-fed patch on FR4, tuned for resonance and match."""
    from importlib.resources import files

    text = (files("antenna_studio.custom") / "examples" / "inset_patch.json").read_text(encoding="utf-8")
    if out is None:
        typer.echo(text, nl=False)
        return
    if out.exists():
        raise _fail(f"{out} exists; choose another name")
    out.write_text(text, encoding="utf-8")
    typer.echo(f"  {out}")


assistant_app = typer.Typer(
    help="The AI design assistant (optional): talk through a design with an AI model (Claude, OpenAI, "
    "Gemini, or any OpenAI-compatible service) and get a checked specification to build and tune. "
    'Needs the "ai" extra.',
    invoke_without_command=True,
)
app.add_typer(assistant_app, name="assistant")
ProviderOpt = Annotated[
    str | None, typer.Option("--provider", help="anthropic, openai, gemini or openai-compatible (default: settings)")
]


def _stream_out(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _unique_path(folder: Path, name: str) -> Path:
    import re

    stem = re.sub(r"\W+", "_", name).strip("_").lower()[:50] or "design"
    path, n = folder / f"{stem}.json", 1
    while path.exists():
        n += 1
        path = folder / f"{stem}_{n}.json"
    return path


def _api_errors() -> tuple[tuple[type[BaseException], ...], tuple[type[BaseException], ...]]:
    """(authentication errors, other API errors) of the installed provider SDKs."""
    auth: list[type[BaseException]] = []
    other: list[type[BaseException]] = []
    for name in ("anthropic", "openai"):
        try:
            mod = __import__(name)
        except ImportError:
            continue
        auth.append(mod.AuthenticationError)
        other.append(mod.APIError)
    try:
        from google.genai import errors as genai_errors
    except ImportError:
        pass
    else:
        other.append(genai_errors.APIError)  # Google reports a bad key as a client error, with its message
    return tuple(auth), tuple(other)


@assistant_app.callback()
def assistant_cmd(
    ctx: typer.Context,
    provider: ProviderOpt = None,
    model: Annotated[str | None, typer.Option("--model", help="model id (default: the provider's)")] = None,
    base_url: Annotated[str | None, typer.Option("--base-url", help="endpoint URL (openai-compatible)")] = None,
    out: Annotated[Path | None, typer.Option("--out", help="specifications folder (default: <projects>/specs)")] = None,
    config: ConfigOpt = None,
) -> None:
    """Talk through a design with an AI model; each checked specification is saved, ready to tune."""
    if ctx.invoked_subcommand is not None:
        return
    from antenna_studio.assistant.chat import AssistantError, DesignChat
    from antenna_studio.assistant.providers import make_backend
    from antenna_studio.assistant.providers import provider as get_provider

    settings = load_settings(config)
    a = settings.assistant
    key = provider or a.provider
    try:
        p = get_provider(key)
        same = key == a.provider  # the settings' model and URL belong to the settings' provider
        backend = make_backend(
            key, model=model or (a.model if same else None), base_url=base_url or (a.base_url if same else None)
        )
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    auth_errors, api_errors = _api_errors()
    folder = out or Path(settings.projects.dir) / "specs"
    chat = DesignChat(backend)
    where = base_url or a.base_url if key == "openai-compatible" else p.label
    typer.secho("Antenna Studio design assistant", bold=True)
    typer.echo(f"{p.label}, model {backend.model}. What you type here is sent to {where}.")
    typer.echo("Describe the antenna you need. /quit to leave.\n")
    while True:
        try:
            text = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            typer.echo()
            return
        if not text:
            continue
        if text in ("/quit", "/exit"):
            return
        typer.echo("\nassistant> ", nl=False)
        try:
            turn = chat.send(
                text,
                on_text=_stream_out,
                on_repair=lambda problems: typer.secho(
                    f"\n\n[checking: {len(problems)} problem(s) sent back to fix]\n", fg=typer.colors.YELLOW
                ),
            )
        except AssistantError as e:
            typer.secho(f"\n{e}", fg=typer.colors.YELLOW)
            continue
        except auth_errors:
            hint = f"set {p.env_key}, or " if p.env_key else ""
            raise _fail(
                f"{p.label} rejected the credentials: {hint}save a key with "
                f"`antenna-studio assistant set-key --provider {key}`"
                + (" (or sign in with `ant auth login`)" if key == "anthropic" else "")
            ) from None
        except api_errors as e:
            typer.secho(f"\n{p.label} returned an error: {e}", fg=typer.colors.YELLOW)
            continue
        typer.echo("\n")
        if turn.spec is not None:
            folder.mkdir(parents=True, exist_ok=True)
            path = _unique_path(folder, str(turn.spec.get("name", "design")))
            path.write_text(json.dumps(turn.spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            fixed = f" after {turn.repairs} correction(s)" if turn.repairs else ""
            typer.secho(f"Specification checked{fixed} and saved: {path}", fg=typer.colors.GREEN)
            typer.echo(f'  build and tune it:  antenna-studio tune "{path}"\n')
            if typer.confirm("Tune it in HFSS now?", default=False):
                _run("tune", str(path), None, None, None, None, None, None, None, None, None, config, False)
        elif turn.problems:
            typer.secho("The specification still has problems, so it was not saved:", fg=typer.colors.YELLOW)
            for problem in turn.problems:
                typer.echo(f"  - {problem}")
            typer.echo()


@assistant_app.command("providers")
def assistant_providers_cmd(config: ConfigOpt = None) -> None:
    """The AI providers, their default models, and whether a key is found for each."""
    import os

    from antenna_studio.assistant.keys import saved_key
    from antenna_studio.assistant.providers import PROVIDERS

    current = load_settings(config).assistant.provider
    rows = []
    for k, p in PROVIDERS.items():
        if saved_key(k):
            found = "keychain"
        elif p.env_key and os.environ.get(p.env_key):
            found = p.env_key
        elif k == "anthropic":
            found = "SDK lookup (ant auth login)"
        else:
            found = "-" if p.key_required else "not needed (local)"
        rows.append([k + (" *" if k == current else ""), p.label, p.default_model or "(set --model)", found])
    typer.echo(_table(rows, ["provider", "name", "default model", "key"]))
    typer.echo("* the default, from settings ([assistant] provider in config.toml)")


@assistant_app.command("set-key")
def assistant_set_key_cmd(provider: ProviderOpt = None, config: ConfigOpt = None) -> None:
    """Save a provider's API key in the system keychain."""
    from antenna_studio.assistant.keys import save_key
    from antenna_studio.assistant.providers import provider as get_provider

    key = provider or load_settings(config).assistant.provider
    try:
        p = get_provider(key)
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    secret = typer.prompt(f"{p.label} API key", hide_input=True).strip()
    if not secret:
        raise _fail("no key entered")
    try:
        save_key(key, secret)
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    typer.echo(f"Saved the {p.label} key in the system keychain.")


@assistant_app.command("forget-key")
def assistant_forget_key_cmd(provider: ProviderOpt = None, config: ConfigOpt = None) -> None:
    """Remove a provider's saved key from the system keychain."""
    from antenna_studio.assistant.keys import forget_key

    key = provider or load_settings(config).assistant.provider
    try:
        removed = forget_key(key)
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    typer.echo("Removed." if removed else "No key was saved for that provider.")


def _quote(text: str) -> str:
    return f'"{text}"' if " " in text else text


@app.command("open")
def open_cmd(
    run: Annotated[
        Path | None,
        typer.Argument(help="run folder or .aedt project (default: the newest run in the projects folder)"),
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Open a run's HFSS project in the AEDT desktop, to look at the design and edit it."""
    from antenna_studio.solver.aedt.launch import latest_run, open_run

    try:
        settings = load_settings(config)
        target = run if run is not None else latest_run(Path(settings.projects.dir))
        opened = open_run(target, settings)
    except AntennaStudioError as e:
        raise _fail(str(e)) from None
    typer.echo(f"Opening {opened.project.name} in AEDT {opened.install.release} (it may take a minute to appear).")
    typer.echo(f"  project  {opened.project}")


@app.command("gui")
def gui_cmd() -> None:
    """Open the desktop app (needs the "gui" extra)."""
    from antenna_studio.gui.app import main as gui_main

    gui_main()


@app.command("report")
def report_cmd(
    run_dir: Annotated[Path, typer.Argument(help="a run folder (it holds result.json)")],
) -> None:
    """Write the design report of a run folder again, from its result.json and s11.csv."""
    from antenna_studio.reporting import write_report

    if not (run_dir / "result.json").is_file():
        raise _fail(f"{run_dir} is not a run folder: it has no result.json")
    try:
        files = write_report(run_dir)
    except (KeyError, ValueError) as e:
        raise _fail(f"the run data in {run_dir} could not be read ({e}); it may predate design reports") from None
    for f in files[:2]:
        typer.echo(f"  {f}")


def _pkg_version(name: str) -> str | None:
    try:
        return dist_version(name)
    except PackageNotFoundError:
        return None


@app.command("doctor")
def doctor_cmd(config: ConfigOpt = None, as_json: JsonOpt = False) -> None:
    """Check this machine: Python, PyAEDT, AEDT installations, disk space and running sessions."""
    settings = load_settings(config)
    backend = compat.detect_backend()
    installs = discovery.find_installs(explicit_root=settings.aedt.root)
    selected: discovery.AedtInstall | None = None
    select_error = None
    try:
        selected = discovery.select_install(installs, settings.aedt.version, settings.aedt.student)
    except AntennaStudioError as e:
        select_error = str(e)

    report: dict[str, Any] = {
        "antenna_studio": antenna_studio.__version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "pyaedt": {"name": backend.name, "version": backend.version} if backend else None,
        "installs": [
            {
                "release": i.release,
                "version": i.version,
                "student": i.student,
                "root": str(i.root),
                "source": i.source,
                "executable": str(i.executable) if i.executable else None,
                "issues": compat.compatibility_issues(backend, i),
            }
            for i in installs
        ],
        "selected": selected.release if selected else None,
        "selection_error": select_error,
        "non_graphical": settings.aedt.non_graphical,
        "projects_dir": str(settings.projects.dir),
        "disk": [
            {"for": d.label, "path": str(d.path), "free_gb": round(d.free_gb, 1)}
            for d in disk_status(settings.projects.dir)
        ],
        "running_aedt_pids": running_aedt_pids(),
        "optional": {
            "PySide6 (gui)": _pkg_version("PySide6-Essentials") or _pkg_version("PySide6"),
            "anthropic (ai)": _pkg_version("anthropic"),
        },
    }
    if as_json:
        typer.echo(json.dumps(report, indent=2))
        return

    ok, warn, bad = (
        (lambda s: typer.secho("  ok   " + s, fg=typer.colors.GREEN)),
        (lambda s: typer.secho("  warn " + s, fg=typer.colors.YELLOW)),
        (lambda s: typer.secho("  FAIL " + s, fg=typer.colors.RED)),
    )
    typer.secho(f"Antenna Studio {report['antenna_studio']}", bold=True)
    ok(f"Python {report['python']} on {report['platform']}")
    if sys.version_info >= (3, 14):
        warn("Python newer than 3.13: PyAEDT may not support it yet")
    if backend:
        ok(f"{backend.name} {backend.version}")
    else:
        bad('PyAEDT not installed: pip install "antenna-studio[aedt]"')

    typer.secho("\nAEDT installations", bold=True)
    if not installs:
        bad("none found (set aedt.root or ANTENNA_STUDIO_AEDT__ROOT if AEDT is installed somewhere unusual)")
    for i in report["installs"]:
        mark = "*" if selected and i["root"] == str(selected.root) else " "
        line = f"{mark} {i['release']:<20} {i['root']}  ({i['source']})"
        if not i["executable"]:
            warn(line + "  - ansysedt not found in this folder")
        elif i["issues"]:
            warn(line)
            for issue in i["issues"]:
                typer.echo("         " + issue)
        else:
            ok(line)
    if selected:
        typer.echo(f"  -> will use {selected.release}" + (" (non-graphical)" if settings.aedt.non_graphical else ""))
    elif installs and select_error:
        bad(select_error)

    typer.secho("\nWorkspace", bold=True)
    typer.echo(f"  projects folder: {report['projects_dir']}")
    for d in report["disk"]:
        (ok if d["free_gb"] >= 2 * settings.projects.min_free_gb else warn)(
            f"{d['free_gb']} GB free ({d['for']}: {d['path']})"
        )
    if report["running_aedt_pids"]:
        warn(f"{len(report['running_aedt_pids'])} AEDT process(es) running; old sessions can lock result files")

    typer.secho("\nOptional features", bold=True)
    for name, v in report["optional"].items():
        (ok if v else warn)(f"{name}: {v or 'not installed'}")


def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
