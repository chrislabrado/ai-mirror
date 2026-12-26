from __future__ import annotations

import json
from pathlib import Path

from app.core.ingest import start_ingest
from app.core.store import EventStore


def test_streaming_resume_idempotent(tmp_path: Path, event_store: EventStore) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    lines = []
    for i in range(25):
        lines.append(
            json.dumps(
                {
                    "role": "user" if i % 2 == 0 else "assistant",
                    "message": f"Turn {i} stays unique after resume.",
                    "ts": f"2026-12-21T12:00:{i:02d}Z",
                }
            )
        )
    (corpus / "session-resume.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (corpus / "manifest.json").write_text(
        json.dumps({"agentId": "resume-agent", "name": "Resume"}),
        encoding="utf-8",
    )

    source_id = "src-resume"
    event_store.register_source(source_id, "grokbot", "Resume corpus", str(corpus))

    first = start_ingest(source_id, store=event_store, background=False, stop_after=10)
    assert first["status"] == "interrupted"
    mid_count = event_store.count()
    assert mid_count == 10
    assert event_store.count_unique_ids() == mid_count

    second = start_ingest(source_id, store=event_store, background=False)
    assert second["status"] == "completed"
    final_count = event_store.count()
    assert final_count == 25
    assert event_store.count_unique_ids() == 25

    # A third pass must not duplicate ids.
    third = start_ingest(source_id, store=event_store, background=False)
    assert third["status"] == "completed"
    assert event_store.count() == 25
    assert event_store.count_unique_ids() == 25
