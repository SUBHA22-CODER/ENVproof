"""Errors a caller is expected to handle."""


class EnvproofError(Exception):
    """Base class. The message is safe to show to a user."""


class ConfigError(EnvproofError):
    """The repository's ENVPROOF configuration is invalid."""


class SourceError(EnvproofError):
    """The source tree could not be read or is too large."""


class SandboxError(EnvproofError):
    """The sandbox itself failed. This says nothing about the repository."""
