"""Desk run pipeline: lens draft → evidence gate → independent critic.

This module is invoked by the desk API. Automated tests exercise the gate
and critic directly and do not run a full corpus analysis.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.analysis.critic import CriticBackend
from app.analysis.evidence_gate import EvidenceGate
from app.core.store import EventStore, get_store
from app.lenses.registry import get_lens, load_lenses
from app.providers.registry import LLMUnavailable, chat_json, llm_available, resolve_model
from app.utils.logger import get_logger

log = get_logger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _corpus_sample(store: EventStore, limit: int = 240) -> str:
    lines: list[str] = []
    for event in store.iter_events(prompt_eligible_only=True, limit=limit):
        lines.append(f"[event:{event.event_id}] [{event.kind}/{event.actor}] {event.text[:500]}")
    return "\n".join(lines)


async def run_lenses(
    lens_ids: list[str] | None = None,
    *,
    store: EventStore | None = None,
    fable: bool | None = None,
    chat=chat_json,
    critic: CriticBackend | None = None,
) -> dict[str, Any]:
    store = store or get_store()
    selected = lens_ids or list(load_lenses())
    run_id = uuid.uuid4().hex
    store.save_run(
        {
            "run_id": run_id,
            "status": "running",
            "lens_ids": selected,
            "started_at": _now(),
        }
    )
    if not llm_available():
        store.save_run(
            {
                "run_id": run_id,
                "status": "failed",
                "lens_ids": selected,
                "error": "No LLM configured.",
                "started_at": _now(),
                "finished_at": _now(),
            }
        )
        return store.get_run(run_id) or {"run_id": run_id, "status": "failed"}

    corpus = _corpus_sample(store)
    gate = EvidenceGate(store=store)
    critic = critic or CriticBackend(chat_json=chat)
    drafted: list[dict[str, Any]] = []
    try:
        for lens_id in selected:
            lens = get_lens(lens_id)
            payload = await chat(
                system=str(lens.get("system") or ""),
                user=f"{lens.get('user') or ''}\n\nCORPUS:\n{corpus}",
                schema_hint=str(lens.get("schema_hint") or ""),
                temperature=0.2,
                max_tokens=4096,
                tier="hard",
                fable=fable,
            )
            for raw in payload.get("findings") or []:
                if not isinstance(raw, dict):
                    continue
                finding = {
                    "finding_id": uuid.uuid4().hex,
                    "run_id": run_id,
                    "lens_id": lens_id,
                    "claim": raw.get("claim") or "",
                    "confidence": raw.get("confidence") or "medium",
                    "evidence": raw.get("evidence") or [],
                    "counter_evidence": raw.get("counter_evidence"),
                    "created_at": _now(),
                }
                drafted.append(finding)
        gated = gate.apply(drafted)
        published = list(gated.accepted)
        critique = await critic.review(published, corpus, fable=fable)
        critic.apply(published, critique)
        for finding in published:
            finding["critique"] = {
                "overall": critique.get("overall"),
                "pendulum_overcorrection": critique.get("pendulum_overcorrection"),
            }
            store.save_finding(finding)
        model_used = None
        try:
            model_used = resolve_model("hard", fable)
        except LLMUnavailable:
            model_used = None
        store.save_run(
            {
                "run_id": run_id,
                "status": "completed",
                "lens_ids": selected,
                "started_at": _now(),
                "finished_at": _now(),
                "model_used": model_used,
            }
        )
        log.info(
            "desk.run_complete",
            extra={
                "run_id": run_id,
                "accepted": len(published),
                "rejected": len(gated.rejected),
            },
        )
    except Exception as exc:  # noqa: BLE001
        store.save_run(
            {
                "run_id": run_id,
                "status": "failed",
                "lens_ids": selected,
                "error": str(exc),
                "started_at": _now(),
                "finished_at": _now(),
            }
        )
        log.error("desk.run_failed", extra={"run_id": run_id, "error": str(exc)})
    return store.get_run(run_id) or {"run_id": run_id}
