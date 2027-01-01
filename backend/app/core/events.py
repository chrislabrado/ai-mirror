"""Normalized, durable event schema.

Every transcript source is reduced to :class:`Event` records so adapters,
lenses, and providers can evolve independently of the pipeline.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

EventKind = Literal[
    "session",
    "turn",
    "tool_call",
    "tool_result",
    "handoff",
    "approval",
    "cost",
    "context_load",
    "thinking_ref",
]

EVENT_KINDS: frozenset[str] = frozenset(
    {
        "session",
        "turn",
        "tool_call",
        "tool_result",
        "handoff",
        "approval",
        "cost",
        "context_load",
        "thinking_ref",
    }
)


def _parse_ts(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e12:
            v = v / 1000.0
        try:
            return datetime.fromtimestamp(v, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


@dataclass(slots=True)
class Event:
    """One durable, source-normalized record."""

    event_id: str
    source: str
    session_id: str
    ts: datetime | None
    kind: str
    actor: str
    text: str
    refs: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in EVENT_KINDS:
            raise ValueError(f"Unknown event kind: {self.kind}")
        if not self.event_id:
            raise ValueError("event_id is required")
        self.text = self.text or ""
        self.actor = self.actor or "unknown"
        self.refs = list(self.refs or [])
        self.meta = dict(self.meta or {})

    @property
    def is_empty_thinking(self) -> bool:
        return self.kind == "thinking_ref" and bool(self.meta.get("empty"))

    @property
    def prompt_eligible(self) -> bool:
        """Empty signed thinking blobs never enter prompts or embeddings."""
        return not self.is_empty_thinking

    def to_row(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["ts"] = self.ts.isoformat() if self.ts else None
        return payload

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Event":
        return cls(
            event_id=str(row["event_id"]),
            source=str(row["source"]),
            session_id=str(row["session_id"]),
            ts=_parse_ts(row.get("ts")),
            kind=str(row["kind"]),
            actor=str(row.get("actor") or "unknown"),
            text=str(row.get("text") or ""),
            refs=list(row.get("refs") or []),
            meta=dict(row.get("meta") or {}),
        )
