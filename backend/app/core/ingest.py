"""Background streaming ingest with resume cursors and progress jobs."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

from app.adapters.registry import detect_adapter, iter_source_files
from app.core.events import Event
from app.core.redact import redact_event
from app.core.store import EventStore, get_store
from app.utils.logger import get_logger

log = get_logger(__name__)

_BATCH = 200
_LOCKS: dict[str, threading.Lock] = {}
_THREADS: dict[str, threading.Thread] = {}


def _lock_for(job_id: str) -> threading.Lock:
    lock = _LOCKS.get(job_id)
    if lock is None:
        lock = threading.Lock()
        _LOCKS[job_id] = lock
    return lock


def start_ingest(
    source_id: str,
    *,
    store: EventStore | None = None,
    background: bool = True,
    stop_after: int | None = None,
) -> dict:
    """Start or resume ingest for a registered source.

    ``stop_after`` is a test hook that interrupts after N events so resume
    can be asserted. Production callers leave it unset.
    """
    store = store or get_store()
    path = store.get_source_path(source_id)
    if not path:
        raise ValueError(f"Unknown source_id: {source_id}")
    existing = store.latest_job_for_source(source_id)
    if existing and existing.get("status") == "running":
        return existing
    job_id = existing["job_id"] if existing and existing.get("status") in {"interrupted", "failed"} else uuid.uuid4().hex
    adapter = detect_adapter(Path(path))
    adapter_name = adapter.source_slug if adapter else None
    if existing and existing.get("job_id") == job_id:
        store.update_job(job_id, status="running", error=None)
    else:
        store.create_job(job_id, source_id, path, adapter_name)
    if background:
        thread = threading.Thread(
            target=_run_job,
            kwargs={
                "job_id": job_id,
                "source_id": source_id,
                "path": path,
                "store": store,
                "stop_after": stop_after,
            },
            daemon=True,
            name=f"ingest-{job_id[:8]}",
        )
        _THREADS[job_id] = thread
        thread.start()
        job = store.get_job(job_id)
        return job or {"job_id": job_id, "status": "running"}
    _run_job(job_id, source_id, path, store, stop_after)
    return store.get_job(job_id) or {"job_id": job_id, "status": "completed"}


def wait_for_job(job_id: str, timeout: float = 30.0) -> None:
    thread = _THREADS.get(job_id)
    if thread is not None:
        thread.join(timeout=timeout)


def _run_job(
    job_id: str,
    source_id: str,
    path: str,
    store: EventStore,
    stop_after: int | None,
) -> None:
    root = Path(path)
    files = iter_source_files(root)
    store.update_job(job_id, files_total=len(files), status="running")
    job = store.get_job(job_id) or {}
    resume_file = job.get("cursor_file")
    resume_offset = int(job.get("cursor_offset") or 0)
    skipping = bool(resume_file)
    events_seen = int(job.get("events_seen") or 0)
    events_written = int(job.get("events_written") or 0)
    files_done = 0
    batch: list[Event] = []

    def flush() -> None:
        nonlocal events_written, batch
        if not batch:
            return
        written, _seen = store.upsert_batch(batch)
        events_written += written
        batch = []
        store.update_job(
            job_id,
            events_written=events_written,
            events_seen=events_seen,
            files_done=files_done,
        )

    try:
        for file_path in files:
            file_key = str(file_path)
            if skipping:
                if file_key != resume_file:
                    files_done += 1
                    continue
                skipping = False
            adapter = detect_adapter(file_path)
            if adapter is None:
                files_done += 1
                store.update_job(job_id, files_done=files_done, cursor_file=file_key, cursor_offset=0)
                continue
            offset = resume_offset if file_key == resume_file else 0
            resume_offset = 0
            resume_file = None
            index = 0
            for event in adapter.iter_events(file_path):
                if index < offset:
                    index += 1
                    continue
                batch.append(redact_event(event))
                events_seen += 1
                index += 1
                if len(batch) >= _BATCH:
                    flush()
                    store.update_job(job_id, cursor_file=file_key, cursor_offset=index)
                if stop_after is not None and events_seen >= stop_after:
                    flush()
                    store.update_job(
                        job_id,
                        status="interrupted",
                        cursor_file=file_key,
                        cursor_offset=index,
                        events_seen=events_seen,
                        events_written=events_written,
                        files_done=files_done,
                    )
                    log.info("ingest.interrupted", extra={"job_id": job_id, "events_seen": events_seen})
                    return
            flush()
            files_done += 1
            store.update_job(
                job_id,
                files_done=files_done,
                cursor_file=file_key,
                cursor_offset=index,
                events_seen=events_seen,
                events_written=events_written,
            )
        store.update_job(
            job_id,
            status="completed",
            files_done=files_done,
            events_seen=events_seen,
            events_written=store.count(),
            finished_at=_now(),
            cursor_file=None,
            cursor_offset=0,
        )
        log.info(
            "ingest.completed",
            extra={"job_id": job_id, "source_id": source_id, "events": store.count()},
        )
    except Exception as exc:  # noqa: BLE001
        flush()
        store.update_job(job_id, status="failed", error=str(exc), finished_at=_now())
        log.error("ingest.failed", extra={"job_id": job_id, "error": str(exc)})


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def iter_prompt_events(store: EventStore | None = None) -> Iterator[Event]:
    store = store or get_store()
    yield from store.iter_events(prompt_eligible_only=True)
