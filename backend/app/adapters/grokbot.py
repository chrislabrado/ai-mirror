"""Grok Bot adapter — staged JSONL + manifest, and legacy position/role/message exports."""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from app.core.events import Event, _parse_ts

_PROBE_LINES = 8


def _load_manifest(directory: Path) -> dict[str, Any]:
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        return {}
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _agent_meta(manifest: dict[str, Any], path: Path) -> dict[str, Any]:
    agents = manifest.get("agents") or manifest.get("agent") or {}
    if isinstance(agents, dict) and path.stem in agents and isinstance(agents[path.stem], dict):
        return dict(agents[path.stem])
    if isinstance(agents, dict) and any(k in agents for k in ("id", "name", "agentId")):
        return dict(agents)
    return {
        k: manifest.get(k)
        for k in ("agentId", "agent_id", "name", "model")
        if k in manifest
    }


class GrokBotAdapter:
    source_slug = "grokbot"
    display_name = "Grok Bot"

    def detect(self, path: Path) -> bool:
        if path.is_dir():
            if (path / "manifest.json").is_file() and any(path.glob("*.jsonl")):
                return True
            for child in list(path.glob("*.jsonl")) + list(path.glob("*.json")):
                if self.detect(child):
                    return True
            return False
        suffix = path.suffix.lower()
        if suffix == ".jsonl":
            return self._detect_jsonl(path)
        if suffix == ".json":
            return self._detect_legacy_json(path)
        return False

    def _detect_jsonl(self, path: Path) -> bool:
        try:
            with path.open("r", encoding="utf-8", errors="ignore") as handle:
                seen = 0
                for raw in handle:
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        return False
                    if isinstance(obj, dict) and (
                        ("role" in obj and ("message" in obj or "text" in obj or "content" in obj))
                        or ("position" in obj and "role" in obj and "message" in obj)
                    ):
                        return True
                    seen += 1
                    if seen >= _PROBE_LINES:
                        break
        except OSError:
            return False
        return False

    def _detect_legacy_json(self, path: Path) -> bool:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        rows = data if isinstance(data, list) else data.get("messages") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not rows:
            return False
        first = rows[0]
        return isinstance(first, dict) and "position" in first and "role" in first and "message" in first

    def iter_events(self, path: Path) -> Iterator[Event]:
        if path.is_dir():
            manifest = _load_manifest(path)
            files = sorted(list(path.glob("*.jsonl")) + list(path.glob("*.json")))
            for child in files:
                if child.name == "manifest.json":
                    continue
                yield from self._iter_file(child, manifest)
            return
        manifest = _load_manifest(path.parent)
        yield from self._iter_file(path, manifest)

    def _iter_file(self, path: Path, manifest: dict[str, Any]) -> Iterator[Event]:
        meta = _agent_meta(manifest, path)
        session_id = str(meta.get("id") or meta.get("agentId") or path.stem)
        if path.suffix.lower() == ".json":
            yield from self._iter_legacy(path, session_id, meta)
            return
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            for line_no, raw in enumerate(handle, start=1):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                yield from self._row_event(obj, session_id, path, line_no, meta)

    def _iter_legacy(self, path: Path, session_id: str, meta: dict[str, Any]) -> Iterator[Event]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        rows = data if isinstance(data, list) else data.get("messages") if isinstance(data, dict) else []
        if not isinstance(rows, list):
            return
        for idx, obj in enumerate(rows):
            if isinstance(obj, dict):
                yield from self._row_event(obj, session_id, path, idx + 1, meta)

    def _row_event(
        self,
        obj: dict[str, Any],
        session_id: str,
        path: Path,
        line_no: int,
        meta: dict[str, Any],
    ) -> Iterator[Event]:
        role = str(obj.get("role") or "unknown")
        text = obj.get("message")
        if text is None:
            text = obj.get("text") or obj.get("content") or ""
        if not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False)
        position = obj.get("position", line_no)
        ts = _parse_ts(obj.get("ts") or obj.get("timestamp") or obj.get("created_at"))
        kind = "turn"
        if role in {"tool", "tool_result"}:
            kind = "tool_result"
        elif obj.get("tool") or obj.get("tool_call"):
            kind = "tool_call"
        yield Event(
            event_id=f"gb:{session_id}:{path.stem}:{position}",
            source=self.source_slug,
            session_id=session_id,
            ts=ts,
            kind=kind,
            actor=role,
            text=text,
            refs=[],
            meta={**meta, "position": position, "file": path.name},
        )
