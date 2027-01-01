from __future__ import annotations

import pytest

from app.analysis.critic import CriticBackend
from app.analysis.evidence_gate import EvidenceGate
from app.core.events import Event


def _event(event_id: str, text: str) -> Event:
    return Event(
        event_id=event_id,
        source="fixture",
        session_id="s1",
        ts=None,
        kind="turn",
        actor="user",
        text=text,
    )


@pytest.mark.asyncio
async def test_evidence_gate_and_critic() -> None:
    events = {
        "evt-1": _event("evt-1", "The critic is a second call and flags pendulum overcorrection."),
        "evt-2": _event("evt-2", "Ship the ingest resume path."),
    }
    gate = EvidenceGate(events=events)

    missing = gate.verify_finding(
        {"finding_id": "f-missing", "claim": "No citation", "evidence": [{"quote": "hello"}]}
    )
    assert missing["verified"] is False
    assert missing["ungrounded"] is True

    unknown = gate.verify_finding(
        {
            "finding_id": "f-unknown",
            "claim": "Cites a ghost",
            "evidence": [{"event_id": "evt-missing", "quote": "The critic is a second call"}],
        }
    )
    assert unknown["verified"] is False

    mismatch = gate.verify_finding(
        {
            "finding_id": "f-mismatch",
            "claim": "Invented quote",
            "evidence": [{"event_id": "evt-1", "quote": "this sentence is not in the event"}],
        }
    )
    assert mismatch["verified"] is False

    good = gate.verify_finding(
        {
            "finding_id": "f-good",
            "claim": "Critic is independent",
            "evidence": [
                {
                    "event_id": "evt-1",
                    "quote": "The critic is a second call and flags pendulum overcorrection.",
                }
            ],
        }
    )
    assert good["verified"] is True
    assert good["event_id"] == "evt-1"

    gated = gate.apply([missing, unknown, mismatch, good])
    assert [f["finding_id"] for f in gated.accepted] == ["f-good"]
    assert len(gated.rejected) == 3

    draft_calls: list[str] = []

    async def fake_chat(**kwargs):
        draft_calls.append(kwargs.get("system") or "")
        return {
            "verdicts": [
                {
                    "finding_id": "f-good",
                    "issue": "pendulum_overcorrection",
                    "severity": "high",
                    "note": "The draft treats one missed check as a global failure.",
                    "event_id": "evt-1",
                }
            ],
            "overall": "The critique exceeds the cited event.",
            "pendulum_overcorrection": True,
            "balance_score": 0.3,
        }

    critic = CriticBackend(chat_json=fake_chat)
    critique = await critic.review([good], "corpus sample")
    assert len(critic.calls) == 1
    assert critique["separate_call"] is True
    assert critique["pendulum_overcorrection"] is True
    assert any(v.get("issue") == "pendulum_overcorrection" for v in critique["verdicts"])

    reviewed = critic.apply([dict(good)], critique)
    assert reviewed[0]["demoted"] is True
    assert reviewed[0]["critic_verdict"] == "pendulum_overcorrection"
