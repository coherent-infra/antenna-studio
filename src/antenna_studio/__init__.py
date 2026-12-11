"""Antenna Studio: synthesise, build, tune and document antennas in a full-wave EM solver."""

__version__ = "0.3.5"

from antenna_studio.core import registry
from antenna_studio.core.models import DesignRequest, SynthesisResult

__all__ = ["DesignRequest", "SynthesisResult", "__version__", "registry"]
