"""Independent adversarial critic.

Runs as a separate LLM call from the drafting pass. Register: candid,
warm-neutral, evidence-first. Flags pendulum overcorrection when critique
exceeds the cited evidence.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.utils.logger import get_logger

log = get_logger(__name__)

ChatFn = Callable[..., Awaitable[dict[str, Any]]]

CRITIC_SYSTEM = (
    "You are the independent adversarial critic for Evidence Desk. You did not "
    "write the draft. Your job is to refute it. Hunt for: (1) sycophancy — "
    "agreement or success claims the cited events do not earn; (2) overreach — "
    "claims stronger than the quotes; (3) pendulum overcorrection — critique "
    "that exceeds the evidence, turns hostile, or treats a local miss as a "
    "global failure; (4) tone drift. The required register is candid, "
    "warm-neutral, and evidence-first. Cite finding handles and event_ids. "
    "Do not invent quotes."
)

CRITIC_SCHEMA = (
    '{verdicts: [{finding_id: str, issue: "sycophancy"|"overreach"|'
    '"pendulum_overcorrection"|"unsupported"|"tone", severity: "low"|"medium"|"high", '
    "note: str, event_id: str|null}], overall: str, "
    "pendulum_overcorrection: bool, balance_score: float}"
)


class CriticBackend:
    """Separate-call critic. Inject ``chat_json`` in tests."""

    def __init__(self, chat_json: ChatFn | None = None) -> None:
        self._chat_json = chat_json
        self.calls: list[dict[str, Any]] = []

    async def _call(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self._chat_json is not None:
            return await self._chat_json(**kwargs)
        from app.providers.registry import chat_json

        return await chat_json(**kwargs)

    async def review(
        self,
        findings: list[dict[str, Any]],
        corpus_sample: str,
        *,
        fable: bool | None = None,
    ) -> dict[str, Any]:
        digest_lines: list[str] = []
        for finding in findings:
            digest_lines.append(
                f"FINDING[{finding.get('finding_id')}] lens={finding.get('lens_id')} "
                f"event_id={finding.get('event_id')} verified={finding.get('verified')}: "
                f"{finding.get('claim')}"
            )
            if finding.get("quote"):
                digest_lines.append(f"  QUOTE: {finding.get('quote')}")
        digest = "\n".join(digest_lines)[:40_000]
        payload = await self._call(
            system=CRITIC_SYSTEM,
            user=(
                f"DRAFT FINDINGS:\n{digest}\n\n"
                f"CORPUS SAMPLE (ground truth):\n{corpus_sample[:30_000]}"
            ),
            schema_hint=CRITIC_SCHEMA,
            temperature=0.2,
            max_tokens=4096,
            tier="hard",
            fable=fable,
        )
        verdicts = [v for v in (payload.get("verdicts") or []) if isinstance(v, dict)]
        pendulum = bool(payload.get("pendulum_overcorrection")) or any(
            v.get("issue") == "pendulum_overcorrection" for v in verdicts
        )
        result = {
            "verdicts": verdicts,
            "overall": payload.get("overall") or "",
            "pendulum_overcorrection": pendulum,
            "balance_score": payload.get("balance_score"),
            "separate_call": True,
        }
        log.info(
            "critic.done",
            extra={"verdicts": len(verdicts), "pendulum": pendulum, "calls": len(self.calls)},
        )
        return result

    def apply(self, findings: list[dict[str, Any]], critique: dict[str, Any]) -> list[dict[str, Any]]:
        by_id = {str(f.get("finding_id")): f for f in findings}
        for verdict in critique.get("verdicts") or []:
            if not isinstance(verdict, dict):
                continue
            finding = by_id.get(str(verdict.get("finding_id") or ""))
            if finding is None:
                continue
            finding["critic_verdict"] = verdict.get("issue")
            finding["critic_note"] = verdict.get("note")
            if verdict.get("severity") == "high" or verdict.get("issue") == "pendulum_overcorrection":
                finding["demoted"] = True
                finding["confidence"] = "low"
        return findings
