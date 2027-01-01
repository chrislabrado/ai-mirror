"""Deterministic evidence gate.

A finding publishes only when it cites a stored event_id and a quote that
is a verbatim or normalized substring of that event's text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.events import Event
from app.core.store import EventStore

_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", (text or "").casefold()).strip()


@dataclass
class GateResult:
    accepted: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.accepted) and not self.rejected


class EvidenceGate:
    """Reject findings that lack a valid event_id or a verified quote."""

    def __init__(self, store: EventStore | None = None, events: dict[str, Event] | None = None) -> None:
        self.store = store
        self._events = events or {}

    def _lookup(self, event_id: str) -> Event | None:
        if event_id in self._events:
            return self._events[event_id]
        if self.store is not None:
            event = self.store.get(event_id)
            if event is not None:
                self._events[event_id] = event
            return event
        return None

    def quote_matches(self, quote: str, text: str) -> bool:
        if not quote or not quote.strip() or not text:
            return False
        if quote in text:
            return True
        return _norm(quote) in _norm(text)

    def verify_finding(self, finding: dict[str, Any]) -> dict[str, Any]:
        evidence = finding.get("evidence") or []
        if not evidence and finding.get("event_id"):
            evidence = [{"event_id": finding.get("event_id"), "quote": finding.get("quote")}]
        verified_any = False
        checked: list[dict[str, Any]] = []
        reasons: list[str] = []
        if not evidence:
            reasons.append("missing_evidence")
        for item in evidence:
            if not isinstance(item, dict):
                reasons.append("malformed_evidence")
                continue
            event_id = item.get("event_id") or item.get("message_id")
            quote = item.get("quote") or item.get("snippet") or ""
            entry = {"event_id": event_id, "quote": quote, "verified": False}
            if not event_id or not isinstance(event_id, str):
                reasons.append("missing_event_id")
                checked.append(entry)
                continue
            event = self._lookup(event_id)
            if event is None:
                reasons.append("unknown_event_id")
                checked.append(entry)
                continue
            if event.is_empty_thinking:
                reasons.append("thinking_ref_excluded")
                checked.append(entry)
                continue
            if self.quote_matches(str(quote), event.text):
                entry["verified"] = True
                verified_any = True
            else:
                reasons.append("quote_mismatch")
            checked.append(entry)
        out = dict(finding)
        out["evidence"] = checked
        out["verified"] = verified_any
        out["ungrounded"] = not verified_any
        if not verified_any:
            out["confidence"] = "low"
            out["reject_reasons"] = reasons or ["unverified"]
        else:
            # Keep the first verified citation on the finding root for the UI.
            first = next(e for e in checked if e.get("verified"))
            out["event_id"] = first["event_id"]
            out["quote"] = first["quote"]
        return out

    def apply(self, findings: list[dict[str, Any]]) -> GateResult:
        result = GateResult()
        for finding in findings:
            checked = self.verify_finding(finding)
            if checked.get("verified"):
                result.accepted.append(checked)
            else:
                result.rejected.append(checked)
        return result
