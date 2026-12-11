"""The contract every antenna type implements.

An antenna is one sub-package of :mod:`antenna_studio.antennas` (or a third-party package that
registers through the ``antenna_studio.antennas`` entry point) exposing a module-level
``definition`` instance of an :class:`AntennaDefinition` subclass.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from antenna_studio.core.errors import DesignInputError, NotAvailableYetError
from antenna_studio.core.geometry import Conductor, Material, with_real_materials
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult

if TYPE_CHECKING:
    from antenna_studio.core.geometry import Model
    from antenna_studio.tuning.base import Tuner


class Family(StrEnum):
    MICROSTRIP = "microstrip"
    WIRE = "wire and printed"
    WIDEBAND = "wideband"
    APERTURE = "aperture and slot"
    TRAVELLING_WAVE = "travelling wave"


class SubstrateUse(StrEnum):
    REQUIRED = "required"  # printed antenna: must have a substrate
    OPTIONAL = "optional"  # printed on a substrate, or built in free space
    NONE = "none"  # all-metal antenna; a substrate is ignored


class NoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AntennaDefinition(ABC):
    """Metadata and behaviour of one antenna type."""

    key: ClassVar[str]
    label: ClassVar[str]
    family: ClassVar[Family]
    substrate_use: ClassVar[SubstrateUse]
    ports: ClassVar[int] = 1
    target_s11_db: ClassVar[float] = -10.0  # match a tuner aims for at the design frequency
    summary: ClassVar[str] = ""
    f0_meaning: ClassVar[str] = "centre frequency"
    Params: ClassVar[type[BaseModel]] = NoParams

    # ---------------- inputs ----------------
    def parse_params(self, req: DesignRequest) -> BaseModel:
        try:
            params = self.Params(**req.params)
        except ValidationError as e:
            msgs = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'params'}: {err['msg']}" for err in e.errors())
            raise DesignInputError(f"{self.label}: {msgs}") from None
        self.validate(req, params)
        return params

    def validate(self, req: DesignRequest, params: Any) -> None:
        """Cross-field checks (override when a parameter depends on f0)."""
        if self.substrate_use is SubstrateUse.REQUIRED and req.substrate is None:
            raise DesignInputError(f"{self.label} is printed: give a substrate and its thickness")

    def request(self, **kwargs: Any) -> DesignRequest:
        return DesignRequest.make(self.key, **kwargs)

    # ---------------- synthesis ----------------
    def synthesize(self, request: DesignRequest | None = None, /, **kwargs: Any) -> SynthesisResult:
        """Starting dimensions. Pass a :class:`DesignRequest` or the keywords of ``DesignRequest.make``."""
        req = request if request is not None else self.request(**kwargs)
        params = self.parse_params(req)
        notes: list[str] = []
        sub = req.design_substrate
        if self.substrate_use is SubstrateUse.NONE and sub is not None:
            notes.append(f"{self.label} is an all-metal antenna: the substrate is ignored.")
            sub = None
        if sub is not None and req.substrate is not None and sub is not req.substrate:
            notes.append(
                f"dispersive board: er {sub.er:.3f} and tan d {sub.tand:.4f} at {req.f0_ghz:g} GHz "
                f"(quoted {req.substrate.er:g} and {req.substrate.tand:g} at {req.substrate.f_spec_ghz:g} GHz)."
            )
        values = self._synthesize(req.f0_ghz, sub, params, notes)
        return SynthesisResult(self.key, {k: float(v) for k, v in values.items()}, tuple(notes))

    @abstractmethod
    def _synthesize(self, f0_ghz: float, sub: SubstrateSpec | None, params: Any, notes: list[str]) -> dict[str, float]:
        """Return the starting dimensions; append human-readable remarks to ``notes``."""

    # ---------------- solver model ----------------
    @property
    def can_build(self) -> bool:
        """True if this antenna provides a solver model (see :meth:`model`)."""
        return type(self)._model is not AntennaDefinition._model

    def variants(self) -> tuple[str, ...]:
        """Names of the solver models this antenna builds, as used in verification records."""
        if not self.can_build:
            return ()
        if self.substrate_use is SubstrateUse.OPTIONAL:
            return (f"{self.key}-wire", f"{self.key}-printed")
        return (self.key,)

    def variant(self, request: DesignRequest) -> str:
        """The variant ``request`` builds."""
        if self.substrate_use is SubstrateUse.OPTIONAL:
            return f"{self.key}-{'printed' if request.substrate is not None else 'wire'}"
        return self.key

    def model(self, request: DesignRequest | None = None, /, **kwargs: Any) -> Model:
        """Solver-neutral model of the antenna at its synthesized starting dimensions."""
        req = request if request is not None else self.request(**kwargs)
        params = self.parse_params(req)
        sub = None if self.substrate_use is SubstrateUse.NONE else req.design_substrate
        m = self._model(req, sub, params, self.synthesize(req))
        m = apply_material_options(m, req, sub)
        m.validate()
        return m

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        raise NotAvailableYetError(f"building {self.label} in the solver is not available yet")

    def tuner(self, request: DesignRequest, model: Model) -> Tuner:
        """The tuner that brings ``model`` to the targets of ``request``."""
        raise NotAvailableYetError(f"tuning {self.label} is not available yet")

    def preview(self, *args: Any, **kwargs: Any) -> Any:
        raise NotAvailableYetError(f"the {self.label} preview is not available yet")

    def __repr__(self) -> str:
        return f"<antenna {self.key!r} ({self.label})>"


def apply_material_options(model: Model, req: DesignRequest, sub: SubstrateSpec | None) -> Model:
    """``model`` (drawn for the board ``sub`` as synthesis saw it) with ``req``'s material options."""
    from antenna_studio.antennas._common import substrate_material

    opts = req.materials
    sigma = opts.conductivity
    conductor = Conductor(opts.conductor, sigma) if sigma is not None else None
    dispersive: dict[str, Material] = {}
    if opts.dispersive and sub is not None and req.substrate is not None and sub.tand > 0:
        drawn = substrate_material(sub).name
        if any(m.name == drawn for m in model.materials):
            board = req.substrate
            f_spec = board.f_spec_ghz if board.f_spec_ghz is not None else req.f0_ghz
            name = substrate_material(board).name + f"_ds{f_spec:g}GHz".replace(".", "p")
            dispersive[drawn] = Material(name, board.er, board.tand, dispersive_at_ghz=f_spec)
    if conductor is None and not dispersive:
        return model
    return with_real_materials(model, conductor, dispersive)
