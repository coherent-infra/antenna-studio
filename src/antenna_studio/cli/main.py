"""Command-line interface.

antenna-studio doctor        check Python, PyAEDT and the AEDT installations
antenna-studio list          antenna types
antenna-studio substrates    substrate catalogue
antenna-studio synth ...     starting dimensions (no solver)
antenna-studio build ...     draw the antenna in HFSS
antenna-studio solve ...     draw and solve once
antenna-studio tune ...      draw, then iterate solves until the antenna meets its targets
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
    as_json: JsonOpt = False,
) -> None:
    """Starting dimensions from closed-form design equations. No solver needed."""
    try:
        d = registry.get(antenna)
        extras = dict(_parse_param(p) for p in (param or []))
        res = d.synthesize(f0=f0, substrate=substrate, h=h, er=er, tand=tand, **extras)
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
AntennaArg = Annotated[str, typer.Argument(help="antenna key or name, see `antenna-studio list`")]
F0Opt = Annotated[str, typer.Option(help="design frequency, e.g. 2.45GHz")]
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


def _run(
    mode: str,
    antenna: str,
    f0: str,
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
) -> None:
    import logging

    from antenna_studio import workflows

    overrides: dict[str, Any] = {"projects": {"dir": out}} if out else {}
    try:
        settings = load_settings(config, **overrides)
        d = registry.get(antenna)
        extras = dict(_parse_param(p) for p in (param or []))
        request = d.request(f0=f0, substrate=substrate, h=h, er=er, tand=tand, **extras)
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
            result = workflows.run(request, settings, mode=mode, graphical=gui, cores=cores)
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
    typer.secho(f"{d.label} at {request.f0_ghz:g} GHz: {mode} finished in {summary['elapsed_s']:.0f} s", bold=True)
    res = summary.get("result")
    if res:
        band = res["band_10db_ghz"]
        typer.echo(f"  resonance      {res['f_res_ghz']:.4f} GHz")
        typer.echo(
            f"  S11 minimum    {res['s11_min_db']:.2f} dB   (at {request.f0_ghz:g} GHz: {res['s11_at_f0_db']:.2f} dB)"
        )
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


@app.command("build")
def build_cmd(
    antenna: AntennaArg, f0: F0Opt, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, out: OutOpt = None, gui: GuiOpt = None,
    config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna in HFSS with ports, open region, far-field sphere and frequency sweep."""
    _run("build", antenna, f0, substrate, h, er, tand, param, out, gui, None, config, as_json)


@app.command("solve")
def solve_cmd(
    antenna: AntennaArg, f0: F0Opt, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, out: OutOpt = None, gui: GuiOpt = None,
    cores: CoresOpt = None, config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna at its synthesized dimensions and solve it once."""
    _run("solve", antenna, f0, substrate, h, er, tand, param, out, gui, cores, config, as_json)


@app.command("tune")
def tune_cmd(
    antenna: AntennaArg, f0: F0Opt, substrate: SubOpt = None, h: HOpt = None, er: ErOpt = None,
    tand: TandOpt = None, param: ParamOpt = None, out: OutOpt = None, gui: GuiOpt = None,
    cores: CoresOpt = None, config: ConfigOpt = None, as_json: JsonOpt = False,
) -> None:  # fmt: skip
    """Draw the antenna, then solve and adjust it until it resonates at f0 with a good match."""
    _run("tune", antenna, f0, substrate, h, er, tand, param, out, gui, cores, config, as_json)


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
        "optional": {"PySide6 (gui)": _pkg_version("PySide6"), "anthropic (ai)": _pkg_version("anthropic")},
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
    if sys.version_info < (3, 10) or sys.version_info >= (3, 14):
        warn("Python outside 3.10-3.13: PyAEDT may not support it yet")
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
