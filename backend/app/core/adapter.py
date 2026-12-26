"""SourceAdapter protocol.

Adapters detect a path and stream :class:`~app.core.events.Event` records.
Pipeline code never branches on a vendor format.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Protocol, runtime_checkable

from app.core.events import Event


@runtime_checkable
class SourceAdapter(Protocol):
    """Detect a transcript source and stream normalized events."""

    source_slug: str
    display_name: str

    def detect(self, path: Path) -> bool:
        """Return True if this adapter recognises ``path``."""

    def iter_events(self, path: Path) -> Iterator[Event]:
        """Yield events from ``path`` without loading the whole corpus."""
