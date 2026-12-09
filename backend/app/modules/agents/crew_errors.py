"""Lightweight crew pipeline errors (importable without loading CrewAI)."""


class CrewGroundingError(RuntimeError):
    """A crew stage kept producing numbers that are not in the verified fact sheet."""


class CrewPipelineError(RuntimeError):
    """The crew could not produce a usable, well-formed result."""
