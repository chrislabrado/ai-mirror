from __future__ import annotations

from pathlib import Path

from app.adapters.claude_code_v2 import ClaudeCodeV2Adapter
from app.core.store import EventStore


def test_claude_code_v2_detect_session_owner(fixtures_dir: Path, event_store: EventStore) -> None:
    adapter = ClaudeCodeV2Adapter()
    dec_path = fixtures_dir / "claude_code_dec2026_session_owner.jsonl"
    july_path = fixtures_dir / "claude_code_july2026_legacy.jsonl"

    assert adapter.detect(dec_path) is True
    assert adapter.detect(july_path) is True

    events = list(adapter.iter_events(dec_path))
    kinds = {e.kind for e in events}
    assert "session" in kinds
    assert "turn" in kinds
    assert "tool_call" in kinds
    assert "tool_result" in kinds
    assert "handoff" in kinds
    assert "approval" in kinds
    assert "cost" in kinds
    assert "context_load" in kinds
    assert "thinking_ref" in kinds

    thinking = [e for e in events if e.kind == "thinking_ref"]
    assert thinking, "expected a thinking_ref event"
    assert all(e.meta.get("empty") is True for e in thinking)
    assert all(e.is_empty_thinking for e in thinking)
    assert all(e.text == "" for e in thinking)

    event_store.upsert_batch(events)
    stored_thinking = [e for e in event_store.iter_events() if e.kind == "thinking_ref"]
    assert stored_thinking
    assert all(e.meta.get("empty") is True for e in stored_thinking)

    prompt_ids = {e.event_id for e in event_store.prompt_corpus()}
    embed_ids = {e.event_id for e in event_store.embedding_documents()}
    for event in stored_thinking:
        assert event.event_id not in prompt_ids
        assert event.event_id not in embed_ids
        assert event.prompt_eligible is False
