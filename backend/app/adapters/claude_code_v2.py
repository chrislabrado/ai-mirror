"""Claude Code v2 adapter — July 2026 legacy headers and Dec 2026 session-owner logs."""
from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.events import Event, _parse_ts

_PROBE_LINES = 12
_DEC_2026_TYPES = frozenset(
    {
        "session-owner",
        "data-flow-records",
        "atis-latch",
        "cost-state",
        "tools-used",
        "last-prompt",
    }
)
_MESSAGE_TYPES = frozenset({"user", "assistant"})


def _read_probe(path: Path) -> list[str]:
    lines: list[str] = []
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for raw in handle:
                line = raw.strip()
                if line:
                    lines.append(line)
                if len(lines) >= _PROBE_LINES:
                    break
    except OSError:
        return []
    return lines


def _parse_line(raw: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


class ClaudeCodeV2Adapter:
    source_slug = "claude_code"
    display_name = "Claude Code"

    def detect(self, path: Path) -> bool:
        if path.is_dir():
            for child in path.rglob("*.jsonl"):
                if self.detect(child):
                    return True
            return False
        if path.suffix.lower() != ".jsonl":
            return False
        lines = _read_probe(path)
        if not lines:
            return False
        first = _parse_line(lines[0]) or {}
        # Dec 2026: line 1 is a session-owner record.
        if first.get("type") == "session-owner" and first.get("sessionId"):
            return True
        blob = "\n".join(lines)
        # Legacy July 2026 headers.
        if '"sessionId"' in blob and (
            '"permissionMode"' in blob
            or '"type":"summary"' in blob
            or '"parentUuid"' in blob
            or '"type": "summary"' in blob
        ):
            return True
        for line in lines:
            obj = _parse_line(line)
            if not obj:
                continue
            rec_type = str(obj.get("type") or "")
            if rec_type in _DEC_2026_TYPES or rec_type.startswith("api-request-"):
                return True
        return False

    def iter_events(self, path: Path) -> Iterator[Event]:
        if path.is_dir():
            for child in sorted(path.rglob("*.jsonl")):
                if self.detect(child):
                    yield from self.iter_events(child)
            return
        session_id = path.stem
        seq = 0
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for line_no, raw in enumerate(handle, start=1):
                raw = raw.strip()
                if not raw:
                    continue
                obj = _parse_line(raw)
                if obj is None:
                    continue
                session_id = str(obj.get("sessionId") or session_id)
                yield from self._record_events(obj, session_id, path, line_no, seq)
                seq += 1

    def _record_events(
        self,
        obj: dict[str, Any],
        session_id: str,
        path: Path,
        line_no: int,
        seq: int,
    ) -> Iterator[Event]:
        rec_type = str(obj.get("type") or "")
        ts = _parse_ts(obj.get("timestamp") or obj.get("ts"))
        base_id = str(obj.get("uuid") or f"{path.stem}:{line_no}")
        meta = {
            k: obj.get(k)
            for k in (
                "accountUuid",
                "organizationUuid",
                "via",
                "cwd",
                "gitBranch",
                "permissionMode",
            )
            if k in obj
        }

        if rec_type == "session-owner" or rec_type == "session":
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:session",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="session",
                actor="system",
                text=str(obj.get("via") or rec_type),
                refs=[],
                meta=meta,
            )
            return

        if rec_type.startswith("api-request-"):
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:api",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="cost" if "cost" in rec_type else "context_load",
                actor="system",
                text=rec_type,
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type == "cost-state":
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:cost",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="cost",
                actor="system",
                text=json.dumps(
                    {k: obj.get(k) for k in ("totalCostUsd", "inputTokens", "outputTokens") if k in obj},
                    ensure_ascii=False,
                ),
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type == "tools-used":
            tools = obj.get("tools") or obj.get("toolsUsed") or []
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:tools",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="tool_call",
                actor="assistant",
                text=json.dumps(tools, ensure_ascii=False)[:2000],
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type == "data-flow-records":
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:flow",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="handoff",
                actor="system",
                text=json.dumps(obj.get("records") or obj.get("data") or rec_type, ensure_ascii=False)[:2000],
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type == "atis-latch":
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:atis",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="approval",
                actor="system",
                text=str(obj.get("state") or obj.get("latch") or "atis-latch"),
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type == "last-prompt":
            prompt = obj.get("lastPrompt") or obj.get("prompt") or ""
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:last-prompt",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="context_load",
                actor="user",
                text=str(prompt),
                refs=[],
                meta={**meta, "record_type": rec_type},
            )
            return

        if rec_type not in _MESSAGE_TYPES:
            return

        message = obj.get("message") if isinstance(obj.get("message"), dict) else obj
        role = str(message.get("role") or rec_type or "unknown")
        content = message.get("content")
        parent = obj.get("parentUuid")
        refs = [str(parent)] if parent else []

        if isinstance(content, str):
            if content.strip():
                yield Event(
                    event_id=f"cc:{session_id}:{base_id}:turn",
                    source=self.source_slug,
                    session_id=session_id,
                    ts=ts,
                    kind="turn",
                    actor=role,
                    text=content.strip(),
                    refs=refs,
                    meta=meta,
                )
            return

        if not isinstance(content, list):
            return

        for idx, block in enumerate(content):
            yield from self._block_events(
                block, session_id, base_id, idx, role, ts, refs, meta
            )

    def _block_events(
        self,
        block: object,
        session_id: str,
        base_id: str,
        idx: int,
        role: str,
        ts: datetime | None,
        refs: list[str],
        meta: dict[str, Any],
    ) -> Iterator[Event]:
        if isinstance(block, str) and block.strip():
            yield Event(
                event_id=f"cc:{session_id}:{base_id}:b{idx}",
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="turn",
                actor=role,
                text=block.strip(),
                refs=refs,
                meta=meta,
            )
            return
        if not isinstance(block, dict):
            return
        btype = str(block.get("type") or "")
        event_id = f"cc:{session_id}:{base_id}:b{idx}"

        if btype == "thinking":
            thinking = block.get("thinking")
            signature = block.get("signature") or block.get("signed")
            empty = not (isinstance(thinking, str) and thinking.strip())
            yield Event(
                event_id=event_id,
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="thinking_ref",
                actor=role,
                text="" if empty else str(thinking)[:500],
                refs=refs,
                meta={
                    **meta,
                    "empty": empty,
                    "signed": bool(signature),
                    "signature_present": bool(signature),
                },
            )
            return

        if btype in {"tool_use", "server_tool_use"}:
            name = block.get("name") or "?"
            preview = json.dumps(block.get("input"), ensure_ascii=False)[:400] if block.get("input") is not None else ""
            yield Event(
                event_id=event_id,
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="tool_call",
                actor=role,
                text=f"{name} {preview}".strip(),
                refs=refs + ([str(block.get("id"))] if block.get("id") else []),
                meta={**meta, "block_type": btype, "tool_name": name},
            )
            return

        if btype in {"tool_result", "advisor_tool_result"}:
            inner = block.get("content")
            if isinstance(inner, list):
                text = " ".join(
                    str(part.get("text") if isinstance(part, dict) else part) for part in inner
                )
            else:
                text = str(inner) if inner is not None else ""
            yield Event(
                event_id=event_id,
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="tool_result",
                actor="tool",
                text=text.strip()[:4000],
                refs=refs + ([str(block.get("tool_use_id"))] if block.get("tool_use_id") else []),
                meta={**meta, "block_type": btype},
            )
            return

        if btype == "tool_addition":
            yield Event(
                event_id=event_id,
                source=self.source_slug,
                session_id=session_id,
                ts=ts,
                kind="tool_call",
                actor=role,
                text=str(block.get("name") or block.get("tool") or "tool_addition"),
                refs=refs,
                meta={**meta, "block_type": btype},
            )
            return

        if btype == "text":
            text = block.get("text")
            if isinstance(text, str) and text.strip():
                yield Event(
                    event_id=event_id,
                    source=self.source_slug,
                    session_id=session_id,
                    ts=ts,
                    kind="turn",
                    actor=role,
                    text=text.strip(),
                    refs=refs,
                    meta=meta,
                )
