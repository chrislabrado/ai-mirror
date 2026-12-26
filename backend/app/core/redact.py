"""Mandatory pre-store redactor.

Sensitive top-level keys are hashed. Secret patterns are stripped from every
string before SQLite, logs, Chroma, or API responses see the payload.
Raw unredacted corpus blobs are never persisted.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.core.events import Event

SENSITIVE_KEYS = frozenset({"credential", "accountUuid", "organizationUuid"})

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"xai-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"xoxb-[A-Za-z0-9\-]+"),
    re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
        re.DOTALL,
    ),
)

_REDACTED = "[REDACTED]"


def hash_sensitive(value: object) -> str:
    raw = "" if value is None else str(value)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


_SENSITIVE_KEY_RE = re.compile(
    r'("?(?:credential|accountUuid|organizationUuid)"?\s*[:=]\s*)(".*?"|\'.*?\'|[^\s,}\]]+)',
    re.IGNORECASE,
)


def redact_text(value: str | None) -> str:
    if not value:
        return "" if value is None else value
    out = value
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub(_REDACTED, out)
    out = _SENSITIVE_KEY_RE.sub(lambda m: f"{m.group(1)}\"{hash_sensitive(m.group(2).strip('\"'))}\"", out)
    return out


def _redact_key(key: str, value: Any) -> Any:
    if key in SENSITIVE_KEYS:
        return hash_sensitive(value)
    return redact_obj(value)


def redact_obj(value: Any) -> Any:
    """Recursively redact secrets and hash sensitive keys."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {str(k): _redact_key(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_obj(item) for item in value)
    return value


def redact_event(event: Event) -> Event:
    """Return a copy of ``event`` safe to persist, embed, log, or return."""
    return Event(
        event_id=redact_text(event.event_id),
        source=event.source,
        session_id=redact_text(event.session_id),
        ts=event.ts,
        kind=event.kind,
        actor=redact_text(event.actor),
        text="" if event.is_empty_thinking else redact_text(event.text),
        refs=[redact_text(ref) for ref in event.refs],
        meta=redact_obj(event.meta),
    )


def redact_json_text(raw: str) -> str:
    """Redact a JSON blob if it parses; otherwise redact as plain text."""
    try:
        parsed = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        # JSONL: redact each line independently.
        if "\n" in raw:
            return "\n".join(redact_json_text(line) if line.strip() else line for line in raw.splitlines())
        return redact_text(raw)
    return json.dumps(redact_obj(parsed), ensure_ascii=False)


def contains_secret(value: str) -> bool:
    return any(pattern.search(value) for pattern in _SECRET_PATTERNS)
