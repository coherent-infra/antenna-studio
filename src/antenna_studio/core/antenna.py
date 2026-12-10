"""The contract every antenna type implements.

An antenna is one sub-package of :mod:`antenna_studio.antennas` (or a third-party package that
registers through the ``antenna_studio.antennas`` entry point) exposing a module-level
``definition`` instance of an :class:`AntennaDefinition` subclass.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from antenna_studio.core.errors import DesignInputError, NotAvailableYetError
from antenna_studio.core.models import DesignRequest, SubstrateSpec, SynthesisResult

if TYPE_CHECKING:
    from antenna_studio.core.geometry import Model
    from antenna_studio.tuning.resonance import ResonanceTuner


class Family(str, Enum):
    MICROSTRIP = "microstrip"
    WIRE = "wire and printed"
    WIDEBAND = "wideband"
    APERTURE = "aperture and slot"
    TRAVELLING_WAVE = "travelling wave"


class SubstrateUse(str, Enum):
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
        sub = req.substrate
        if self.substrate_use is SubstrateUse.NONE and sub is not None:
            notes.append(f"{self.label} is an all-metal antenna: the substrate is ignored.")
            sub = None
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
        sub = None if self.substrate_use is SubstrateUse.NONE else req.substrate
        m = self._model(req, sub, params, self.synthesize(req))
        m.validate()
        return m

    def _model(self, req: DesignRequest, sub: SubstrateSpec | None, params: Any, synth: SynthesisResult) -> Model:
        raise NotAvailableYetError(f"building {self.label} in the solver is not available yet")

    def tuner(self, request: DesignRequest, model: Model) -> ResonanceTuner:
        """The tuner that brings ``model`` to the targets of ``request``."""
        raise NotAvailableYetError(f"tuning {self.label} is not available yet")

    def preview(self, *args: Any, **kwargs: Any) -> Any:
        raise NotAvailableYetError(f"the {self.label} preview is not available yet")

    def __repr__(self) -> str:
        return f"<antenna {self.key!r} ({self.label})>"
