"""Idempotent streaming EventStore backed by SQLite.

Batch transactions upsert on ``event_id`` so interrupted multi-GB ingests
resume with zero duplicates. Chroma indexing is optional, lazy, and only
sees redacted, prompt-eligible text.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.events import Event
from app.core.redact import redact_event, redact_obj, redact_text
from app.utils.logger import get_logger

log = get_logger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    session_id TEXT NOT NULL,
    ts TEXT,
    kind TEXT NOT NULL,
    actor TEXT NOT NULL,
    text TEXT NOT NULL,
    refs TEXT NOT NULL,
    meta TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_session ON events(session_id, ts);
CREATE INDEX IF NOT EXISTS ix_events_kind ON events(kind);
CREATE INDEX IF NOT EXISTS ix_events_source ON events(source);

CREATE TABLE IF NOT EXISTS ingest_jobs (
    job_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    path TEXT NOT NULL,
    adapter TEXT,
    status TEXT NOT NULL,
    files_total INTEGER NOT NULL DEFAULT 0,
    files_done INTEGER NOT NULL DEFAULT 0,
    events_written INTEGER NOT NULL DEFAULT 0,
    events_seen INTEGER NOT NULL DEFAULT 0,
    cursor_file TEXT,
    cursor_offset INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS registered_sources (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS desk_runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    lens_ids TEXT NOT NULL,
    error TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    model_used TEXT
);

CREATE TABLE IF NOT EXISTS desk_findings (
    finding_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    lens_id TEXT NOT NULL,
    claim TEXT NOT NULL,
    confidence TEXT NOT NULL,
    event_id TEXT,
    quote TEXT,
    verified INTEGER NOT NULL DEFAULT 0,
    ungrounded INTEGER NOT NULL DEFAULT 0,
    critic_verdict TEXT,
    critic_note TEXT,
    demoted INTEGER NOT NULL DEFAULT 0,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_findings_run ON desk_findings(run_id);

CREATE TABLE IF NOT EXISTS desk_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventStore:
    """SQLite event store with idempotent upserts and job progress."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def upsert_batch(self, events: Iterable[Event]) -> tuple[int, int]:
        """Insert or replace a batch. Returns (written, seen)."""
        written = 0
        seen = 0
        now = _utcnow()
        rows: list[tuple[Any, ...]] = []
        for raw in events:
            seen += 1
            event = redact_event(raw)
            rows.append(
                (
                    event.event_id,
                    event.source,
                    event.session_id,
                    event.ts.isoformat() if event.ts else None,
                    event.kind,
                    event.actor,
                    event.text,
                    json.dumps(event.refs, ensure_ascii=False),
                    json.dumps(event.meta, ensure_ascii=False),
                    now,
                )
            )
        if not rows:
            return 0, 0
        with self._conn:
            self._conn.executemany(
                """
                INSERT INTO events (
                    event_id, source, session_id, ts, kind, actor, text, refs, meta, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    source=excluded.source,
                    session_id=excluded.session_id,
                    ts=excluded.ts,
                    kind=excluded.kind,
                    actor=excluded.actor,
                    text=excluded.text,
                    refs=excluded.refs,
                    meta=excluded.meta
                """,
                rows,
            )
            written = len(rows)
        self._index_batch([redact_event(e) for e in events])
        return written, seen

    def _index_batch(self, events: list[Event]) -> None:
        """Post-batch indexing. Chroma is optional and lazy."""
        from app.config import settings

        if not settings.chroma_enabled:
            return
        eligible = [e for e in events if e.prompt_eligible and e.text.strip()]
        if not eligible:
            return
        try:
            from app.services.embeddings import upsert_messages

            upsert_messages(
                ids=[e.event_id for e in eligible],
                documents=[redact_text(e.text)[:3000] for e in eligible],
                metadatas=[
                    {
                        "event_id": e.event_id,
                        "session_id": e.session_id,
                        "source": e.source,
                        "kind": e.kind,
                        "actor": e.actor,
                    }
                    for e in eligible
                ],
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("store.chroma_index_failed", extra={"error": str(exc)})

    def get(self, event_id: str) -> Event | None:
        row = self._conn.execute(
            "SELECT * FROM events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return self._row_to_event(row) if row else None

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def count_unique_ids(self) -> int:
        return int(
            self._conn.execute("SELECT COUNT(DISTINCT event_id) FROM events").fetchone()[0]
        )

    def iter_events(
        self,
        *,
        prompt_eligible_only: bool = False,
        session_id: str | None = None,
        limit: int | None = None,
    ) -> Iterator[Event]:
        sql = "SELECT * FROM events"
        params: list[Any] = []
        clauses: list[str] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY ts IS NULL, ts, event_id"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        for row in self._conn.execute(sql, params):
            event = self._row_to_event(row)
            if prompt_eligible_only and not event.prompt_eligible:
                continue
            yield event

    def summary(self) -> dict[str, Any]:
        total = self.count()
        sessions = int(
            self._conn.execute("SELECT COUNT(DISTINCT session_id) FROM events").fetchone()[0]
        )
        by_source = {
            row["source"]: row["n"]
            for row in self._conn.execute(
                "SELECT source, COUNT(*) AS n FROM events GROUP BY source"
            )
        }
        by_kind = {
            row["kind"]: row["n"]
            for row in self._conn.execute(
                "SELECT kind, COUNT(*) AS n FROM events GROUP BY kind"
            )
        }
        epochs = [
            {"epoch": row["epoch"], "events": row["n"]}
            for row in self._conn.execute(
                """
                SELECT substr(ts, 1, 7) AS epoch, COUNT(*) AS n
                FROM events
                WHERE ts IS NOT NULL AND kind != 'thinking_ref'
                GROUP BY epoch
                ORDER BY epoch
                """
            )
        ]
        return redact_obj(
            {
                "events": total,
                "sessions": sessions,
                "sources": by_source,
                "kinds": by_kind,
                "epochs": epochs,
            }
        )

    def prompt_corpus(self, *, limit: int = 400) -> list[Event]:
        return list(self.iter_events(prompt_eligible_only=True, limit=limit))

    def embedding_documents(self) -> list[Event]:
        return [e for e in self.iter_events() if e.prompt_eligible and e.text.strip()]

    def dump_sqlite_text(self) -> str:
        """Return every stored text/meta value — used by leak tests."""
        chunks: list[str] = []
        for row in self._conn.execute("SELECT event_id, session_id, actor, text, refs, meta FROM events"):
            chunks.append(" ".join(str(row[k]) for k in row.keys()))
        for row in self._conn.execute("SELECT path, error FROM ingest_jobs"):
            chunks.append(" ".join(str(row[k] or "") for k in row.keys()))
        return "\n".join(chunks)

    def create_job(self, job_id: str, source_id: str, path: str, adapter: str | None) -> None:
        now = _utcnow()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO ingest_jobs (
                    job_id, source_id, path, adapter, status, started_at, updated_at
                ) VALUES (?, ?, ?, ?, 'running', ?, ?)
                """,
                (job_id, source_id, path, adapter, now, now),
            )

    def update_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields = dict(fields)
        fields["updated_at"] = _utcnow()
        assignments = ", ".join(f"{k} = ?" for k in fields)
        values = list(fields.values()) + [job_id]
        with self._conn:
            self._conn.execute(
                f"UPDATE ingest_jobs SET {assignments} WHERE job_id = ?",
                values,
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM ingest_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        return redact_obj(dict(row)) if row else None

    def latest_job_for_source(self, source_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            """
            SELECT * FROM ingest_jobs
            WHERE source_id = ?
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (source_id,),
        ).fetchone()
        return redact_obj(dict(row)) if row else None

    def register_source(self, source_id: str, kind: str, label: str, path: str) -> dict[str, Any]:
        now = _utcnow()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO registered_sources (source_id, kind, label, path, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    kind=excluded.kind, label=excluded.label, path=excluded.path
                """,
                (source_id, kind, label, path, now),
            )
        return self.get_source(source_id) or {}

    def get_source(self, source_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT source_id, kind, label, created_at FROM registered_sources WHERE source_id = ?",
            (source_id,),
        ).fetchone()
        return dict(row) if row else None

    def get_source_path(self, source_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT path FROM registered_sources WHERE source_id = ?",
            (source_id,),
        ).fetchone()
        return str(row["path"]) if row else None

    def list_sources(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT source_id, kind, label, created_at FROM registered_sources ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]

    def save_run(self, run: dict[str, Any]) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO desk_runs (run_id, status, lens_ids, error, started_at, finished_at, model_used)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    error=excluded.error,
                    finished_at=excluded.finished_at,
                    model_used=excluded.model_used
                """,
                (
                    run["run_id"],
                    run["status"],
                    json.dumps(run.get("lens_ids") or []),
                    run.get("error"),
                    run["started_at"],
                    run.get("finished_at"),
                    run.get("model_used"),
                ),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM desk_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if not row:
            return None
        payload = dict(row)
        payload["lens_ids"] = json.loads(payload["lens_ids"])
        return redact_obj(payload)

    def save_finding(self, finding: dict[str, Any]) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO desk_findings (
                    finding_id, run_id, lens_id, claim, confidence, event_id, quote,
                    verified, ungrounded, critic_verdict, critic_note, demoted, payload, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    claim=excluded.claim,
                    confidence=excluded.confidence,
                    event_id=excluded.event_id,
                    quote=excluded.quote,
                    verified=excluded.verified,
                    ungrounded=excluded.ungrounded,
                    critic_verdict=excluded.critic_verdict,
                    critic_note=excluded.critic_note,
                    demoted=excluded.demoted,
                    payload=excluded.payload
                """,
                (
                    finding["finding_id"],
                    finding["run_id"],
                    finding["lens_id"],
                    redact_text(finding.get("claim") or ""),
                    finding.get("confidence") or "low",
                    finding.get("event_id"),
                    redact_text(finding.get("quote") or ""),
                    1 if finding.get("verified") else 0,
                    1 if finding.get("ungrounded") else 0,
                    finding.get("critic_verdict"),
                    redact_text(finding.get("critic_note") or ""),
                    1 if finding.get("demoted") else 0,
                    json.dumps(redact_obj(finding), ensure_ascii=False),
                    finding.get("created_at") or _utcnow(),
                ),
            )

    def list_findings(self, run_id: str | None = None) -> list[dict[str, Any]]:
        if run_id:
            rows = self._conn.execute(
                "SELECT payload FROM desk_findings WHERE run_id = ? ORDER BY created_at",
                (run_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT payload FROM desk_findings ORDER BY created_at DESC"
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                out.append(redact_obj(json.loads(row["payload"])))
            except json.JSONDecodeError:
                continue
        return out

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute(
            "SELECT value FROM desk_settings WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO desk_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, json.dumps(value)),
            )

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> Event:
        return Event.from_row(
            {
                "event_id": row["event_id"],
                "source": row["source"],
                "session_id": row["session_id"],
                "ts": row["ts"],
                "kind": row["kind"],
                "actor": row["actor"],
                "text": row["text"],
                "refs": json.loads(row["refs"] or "[]"),
                "meta": json.loads(row["meta"] or "{}"),
            }
        )


_STORE: EventStore | None = None


def get_store() -> EventStore:
    global _STORE
    if _STORE is None:
        from app.config import settings

        _STORE = EventStore(settings.event_store_path)
    return _STORE


def reset_store(store: EventStore | None = None) -> None:
    global _STORE
    if _STORE is not None and store is not _STORE:
        try:
            _STORE.close()
        except Exception:  # noqa: BLE001
            pass
    _STORE = store
