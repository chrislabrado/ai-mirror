"""Compatibility facade over :mod:`app.providers.registry`."""
from __future__ import annotations

from app.providers.registry import (
    LLMUnavailable,
    Tier,
    chat_json,
    llm_available,
    resolve_model,
)

__all__ = ["LLMUnavailable", "Tier", "chat_json", "llm_available", "resolve_model"]
