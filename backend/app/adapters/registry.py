"""Adapter registry and source-file walking."""
from __future__ import annotations

from pathlib import Path

from app.adapters.claude_code_v2 import ClaudeCodeV2Adapter
from app.adapters.grokbot import GrokBotAdapter
from app.core.adapter import SourceAdapter

ADAPTERS: list[SourceAdapter] = [
    ClaudeCodeV2Adapter(),
    GrokBotAdapter(),
]

_SKIP_NAMES = frozenset({"manifest.json"})
_SUFFIXES = frozenset({".jsonl", ".json"})


def detect_adapter(path: Path) -> SourceAdapter | None:
    target = path
    if path.is_dir():
        for adapter in ADAPTERS:
            if adapter.detect(path):
                return adapter
        for child in sorted(path.rglob("*")):
            if child.is_file() and child.suffix.lower() in _SUFFIXES:
                found = detect_adapter(child)
                if found:
                    return found
        return None
    for adapter in ADAPTERS:
        try:
            if adapter.detect(target):
                return adapter
        except OSError:
            continue
    return None


def iter_source_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name in _SKIP_NAMES:
            continue
        if path.suffix.lower() in _SUFFIXES:
            files.append(path)
    return files
