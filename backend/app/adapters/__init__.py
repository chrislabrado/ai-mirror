"""Transcript source adapters."""

from app.adapters.claude_code_v2 import ClaudeCodeV2Adapter
from app.adapters.grokbot import GrokBotAdapter
from app.adapters.registry import ADAPTERS, detect_adapter

__all__ = ["ADAPTERS", "ClaudeCodeV2Adapter", "GrokBotAdapter", "detect_adapter"]
