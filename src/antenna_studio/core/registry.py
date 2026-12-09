"""Finds antenna types: the built-ins plus any registered under the ``antenna_studio.antennas`` entry point."""

from __future__ import annotations

import importlib
import logging
from functools import cache
from importlib.metadata import entry_points

from antenna_studio.core.antenna import AntennaDefinition
from antenna_studio.core.errors import UnknownAntennaError

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "antenna_studio.antennas"

BUILTIN = (
    "patch", "cp_patch", "uslot_patch", "patch_array", "mimo", "ebg_patch", "reconfigurable", "rectenna",
    "dipole", "monopole", "yagi", "bsfa", "vivaldi", "lpda", "slot", "horn", "helix",
)  # fmt: skip


def _norm(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


@cache
def _load() -> dict[str, AntennaDefinition]:
    found: dict[str, AntennaDefinition] = {}
    for mod in BUILTIN:
        d = importlib.import_module(f"antenna_studio.antennas.{mod}").definition
        found[d.key] = d
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            d = ep.load()
            d = d() if isinstance(d, type) else d
        except Exception:  # a broken plug-in must not take the application down
            log.exception("could not load antenna plug-in %r", ep.name)
            continue
        if not isinstance(d, AntennaDefinition):
            log.error("plug-in %r is not an AntennaDefinition", ep.name)
        elif d.key in found:
            log.warning("plug-in %r ignored: antenna key %r already exists", ep.name, d.key)
        else:
            found[d.key] = d
    return found


def all_antennas() -> list[AntennaDefinition]:
    return list(_load().values())


def keys() -> list[str]:
    return list(_load())


def get(name: str) -> AntennaDefinition:
    """Look up by key (``cp_patch``), label (``CP Patch``) or a loose spelling (``cp-patch``, ``Yagi-Uda``)."""
    table = _load()
    if name in table:
        return table[name]
    wanted = _norm(name)
    for d in table.values():
        if wanted in (_norm(d.key), _norm(d.label)):
            return d
    raise UnknownAntennaError(f"unknown antenna {name!r}; available: {', '.join(table)}")
