"""
File: errors.py
Description: Shared exceptions for LLM requests and authentication.
Author(s): Tyler Black
"""


class LlmError(Exception):
    """Base class for every LLM failure."""


class LlmUnavailableError(LlmError):
    """The model or its authentication service could not answer."""
