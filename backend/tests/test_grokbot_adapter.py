from __future__ import annotations

from pathlib import Path

from app.adapters.grokbot import GrokBotAdapter


def test_grokbot_adapter(fixtures_dir: Path) -> None:
    adapter = GrokBotAdapter()
    staged = fixtures_dir / "grokbot"
    legacy = fixtures_dir / "grokbot_legacy.json"

    assert adapter.detect(staged) is True
    assert adapter.detect(staged / "session-a.jsonl") is True
    assert adapter.detect(legacy) is True

    staged_events = list(adapter.iter_events(staged))
    assert len(staged_events) == 3
    assert staged_events[0].actor == "user"
    assert "critic ran as a separate call" in staged_events[0].text
    assert staged_events[0].meta.get("name") == "Jarvis" or staged_events[0].session_id == "session-a"
    assert all(e.source == "grokbot" for e in staged_events)
    assert all(e.event_id for e in staged_events)

    legacy_events = list(adapter.iter_events(legacy))
    assert len(legacy_events) == 3
    assert legacy_events[0].text == "Open the staged grokbot folder."
    assert legacy_events[1].actor == "assistant"
    assert legacy_events[2].meta.get("position") == 2
