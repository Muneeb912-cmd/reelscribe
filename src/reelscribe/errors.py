"""Exception types raised by reelscribe."""

from __future__ import annotations


class ReelscribeError(Exception):
    """Base class for every error reelscribe raises on purpose."""


class ConfigError(ReelscribeError):
    """The configuration is missing a value or has an invalid one."""


class SourceError(ReelscribeError):
    """A video could not be resolved or downloaded."""


class MediaError(ReelscribeError):
    """Audio extraction or chunking failed."""


class TranscriptionError(ReelscribeError):
    """A transcription provider failed."""


class ProviderError(ReelscribeError):
    """An LLM provider call failed."""


class PluginNotFoundError(ReelscribeError):
    """No plugin is registered under the requested name."""


class MissingDependencyError(ReelscribeError):
    """An optional dependency for a provider is not installed."""

    def __init__(self, package: str, extra: str) -> None:
        super().__init__(
            f"The '{package}' package is required for this feature. "
            f"Install it with: pip install 'reelscribe[{extra}]'"
        )
        self.package = package
        self.extra = extra
