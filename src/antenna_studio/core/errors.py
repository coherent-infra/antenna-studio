"""Exception hierarchy. Catch ``AntennaStudioError`` to handle anything this package raises on purpose."""

from __future__ import annotations


class AntennaStudioError(Exception):
    """Base class for all errors raised on purpose by Antenna Studio."""


class DesignInputError(AntennaStudioError, ValueError):
    """The design request is incomplete or outside the range an antenna supports."""


class UnknownAntennaError(AntennaStudioError, KeyError):
    """No registered antenna matches the given name."""

    def __str__(self) -> str:  # KeyError would otherwise print the repr with quotes
        return str(self.args[0]) if self.args else "unknown antenna"


class NotAvailableYetError(AntennaStudioError, NotImplementedError):
    """The feature is on the roadmap but not available in this version (see docs/roadmap.md)."""


class SolverError(AntennaStudioError):
    """The EM solver failed or returned unusable data."""


class SolverNotFoundError(SolverError):
    """No usable AEDT installation or Python API was found."""


class InsufficientDiskSpaceError(AntennaStudioError):
    """Not enough free disk space to start a solve."""


class RunCancelledError(AntennaStudioError):
    """The run was cancelled (checked before each solve, so AEDT is closed cleanly)."""
