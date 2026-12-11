"""Write a run folder's design report: figures, ``report.html`` and ``report.md``."""

from __future__ import annotations

import base64
import logging
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, select_autoescape

from antenna_studio.assets import css_font_faces
from antenna_studio.core.geometry import Model
from antenna_studio.reporting import figures
from antenna_studio.reporting.data import Figure, Report, load

log = logging.getLogger(__name__)


def _model(d: dict[str, Any], run_dir: Path) -> Model | None:
    """The run's model, rebuilt from its inputs (synthesis is deterministic), for the geometry figure."""
    if d.get("kind") == "custom":
        from antenna_studio.custom.build import load as load_spec

        try:
            return load_spec(run_dir / "spec.json").model
        except Exception as e:  # a spec this version can no longer read: no geometry figure
            log.warning("the geometry figure was skipped: %s", e)
            return None
    if d.get("kind") != "antenna":
        return None
    from antenna_studio.core import registry
    from antenna_studio.core.models import DesignRequest, MaterialOptions, SubstrateSpec

    try:
        antenna = registry.get(d["antenna"])
        sub = d.get("substrate")
        mo = d.get("material_options") or {}
        req = DesignRequest(
            antenna=antenna.key,
            f0_ghz=d["f0_ghz"],
            substrate=SubstrateSpec(**sub) if sub else None,
            params=dict(d.get("params") or {}),
            materials=MaterialOptions(conductor=mo.get("conductor", "pec"), dispersive=mo.get("dispersive", False)),
        )
        return antenna.model(req)
    except Exception as e:  # an antenna whose model changed since the run: no geometry figure
        log.warning("the geometry figure was skipped: %s", e)
        return None


def _figures(rep: Report, d: dict[str, Any], resp: Any) -> None:
    out = rep.run_dir / "figures"
    f0 = d["f0_ghz"]
    n = 0

    def add(key: str, path: Path | None, caption: str) -> None:
        nonlocal n
        if path is None:
            return
        n += 1
        rep.figures[key] = Figure(n, path.relative_to(rep.run_dir).as_posix(), f"Figure {n}. {caption}")

    model = _model(d, rep.run_dir)
    if model is not None:
        final = {v["name"]: v["final"] for v in d.get("variables", [])}
        try:
            path, plane = figures.geometry_figure(model, final, out / "geometry.png")
            add("geometry", path, f"Final geometry, projected on the {plane} plane. Dimensions in mm.")
        except Exception as e:  # a drawing problem must not cost the rest of the report
            log.warning("the geometry figure could not be drawn: %s", e)
    if resp is not None:
        band = tuple(d["band_ghz"]) if d.get("band_ghz") else None
        add(
            "s11",
            figures.s11_figure(resp, f0, out / "s11.png", band),
            "|S11| of the final solve. Shaded: below −10 dB; dashed line: design frequency.",
        )
        if not (d.get("plan") or {}).get("wave_port"):  # a wave port's impedance is the mode's own
            add(
                "impedance",
                figures.impedance_figure(resp, f0, out / "impedance.png"),
                "Input impedance of the final solve; dotted line: 50 Ω.",
            )
    its = (d.get("tuning") or {}).get("iterations") or []
    add(
        "tuning",
        figures.tuning_figure(its, f0, out / "tuning.png"),
        "Tuning progress: frequency of the S11 minimum and S11 at the design frequency, per solve.",
    )


_UNIT_GAP = re.compile(r"(\d) (GHz|MHz|kHz|dBi|dB|%|Ω|mm|min|s|h|passes|points)\b|(\d) (%|Ω)")


def keep_units(value: Any) -> Any:
    """A number and its unit never break across lines (non-breaking space), in every output value."""
    if not isinstance(value, str):
        return value
    return _UNIT_GAP.sub(lambda m: f"{m.group(1) or m.group(3)}\u00a0{m.group(2) or m.group(4)}", value)


def _env() -> Environment:
    env = Environment(
        finalize=keep_units,
        loader=PackageLoader("antenna_studio.reporting", "templates"),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters["md"] = lambda s: str(s).replace("|", "\\|")
    return env


def _data_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def write_report(run_dir: str | Path) -> list[Path]:
    """Write ``figures/``, ``report.html`` and ``report.md`` in ``run_dir`` from its ``result.json`` and
    ``s11.csv``. Returns the files written."""
    run_dir = Path(run_dir)
    rep, d, resp = load(run_dir)
    _figures(rep, d, resp)
    env = _env()
    images = {k: _data_uri(run_dir / f.file) for k, f in rep.figures.items()}
    html = run_dir / "report.html"
    page = env.get_template("report.html.j2").render(r=rep, images=images, font_faces=css_font_faces())
    html.write_text(page, encoding="utf-8")
    md = run_dir / "report.md"
    md.write_text(env.get_template("report.md.j2").render(r=rep), encoding="utf-8")
    log.info("report written: %s", html)
    return [html, md, *(run_dir / f.file for f in rep.figures.values())]
