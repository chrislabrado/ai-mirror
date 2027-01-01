from __future__ import annotations

import io
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from app.adapters.claude_code_v2 import ClaudeCodeV2Adapter
from app.core.redact import redact_text
from app.core.store import EventStore
from app.utils.logger import RedactingFilter

RAW_VALUES = [
    "acct-SECRET-111",
    "org-SECRET-222",
    "raw-credential-value",
    "sk-testSECRETKEY123456",
    "xai-testSECRETKEY123456",
    "ghp_abcdefghijklmnopqrstuvwxyz1234",
    "github_pat_abcdefghijklmnopqrstuvwxyz",
    "tok_live_ABCDEFG123456",
    "xoxb-1234567890-abcdef",
    "MIIFakeKeyMaterialForRedactionTestOnly",
]


def _assert_clean(blob: str) -> None:
    for secret in RAW_VALUES:
        assert secret not in blob, f"leaked {secret!r}"


def test_redactor_zero_leak(fixtures_dir: Path, event_store: EventStore, tmp_path: Path, monkeypatch) -> None:
    adapter = ClaudeCodeV2Adapter()
    path = fixtures_dir / "redact_leak.jsonl"
    events = list(adapter.iter_events(path))
    event_store.upsert_batch(events)

    sqlite_blob = event_store.dump_sqlite_text()
    _assert_clean(sqlite_blob)

    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("redact-leak-test")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.info("ingest payload %s", path.read_text(encoding="utf-8"))
    _assert_clean(log_stream.getvalue())

    chroma_docs: list[str] = []

    def fake_upsert(*, ids, documents, metadatas, embeddings=None):
        chroma_docs.extend(documents)
        chroma_docs.extend(str(m) for m in metadatas)

    monkeypatch.setattr("app.config.settings.chroma_enabled", True)
    monkeypatch.setattr("app.services.embeddings.upsert_messages", fake_upsert)
    event_store._index_batch(events)
    _assert_clean("\n".join(chroma_docs) if chroma_docs else "")
    # Even if indexing was skipped, redacted store text is the source of truth.
    for event in event_store.embedding_documents():
        _assert_clean(event.text)
        _assert_clean(str(event.meta))

    from app.core.store import reset_store
    from app.main import app

    reset_store(event_store)
    client = TestClient(app)
    summary = client.get("/desk/corpus/summary")
    assert summary.status_code == 200
    _assert_clean(summary.text)

    # Direct redactor coverage for the required patterns.
    sample = (
        "sk-testSECRETKEY123456 xai-testSECRETKEY123456 "
        "ghp_abcdefghijklmnopqrstuvwxyz1234 github_pat_abcdefghijklmnopqrstuvwxyz "
        "Bearer tok_live_ABCDEFG123456 xoxb-1234567890-abcdef "
        "-----BEGIN RSA PRIVATE KEY-----\nMIIFakeKeyMaterialForRedactionTestOnly\n-----END RSA PRIVATE KEY-----"
    )
    redacted = redact_text(sample)
    _assert_clean(redacted)
