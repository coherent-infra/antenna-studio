"""Command-line interface.

antenna-studio doctor        check Python, PyAEDT and the AEDT installations
antenna-studio list          antenna types
antenna-studio substrates    substrate catalogue
antenna-studio synth ...     starting dimensions (no solver)
"""

from __future__ import annotations

import json
import platform
import sys
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as dist_version
from pathlib import Path
from typing import Annotated, Any

import typer

import antenna_studio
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
                "f0": d.f0_meaning,
                "params": params,
            }
        )
    if as_json:
        typer.echo(json.dumps(items, indent=2))
        return
    rows = [[i["key"], i["label"], i["family"], i["substrate"], ", ".join(i["params"]) or "-"] for i in items]
    typer.echo(_table(rows, ["key", "name", "family", "substrate", "extra parameters"]))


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
