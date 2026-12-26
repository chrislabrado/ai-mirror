from __future__ import annotations

from fastapi.testclient import TestClient

from app.lenses.registry import REQUIRED_LENS_IDS, load_lenses
from app.main import app


def test_lens_registry_has_ten_lenses() -> None:
    lenses = load_lenses()
    assert set(REQUIRED_LENS_IDS) <= set(lenses)
    for lens_id in REQUIRED_LENS_IDS:
        assert lenses[lens_id]["requires_event_id_citations"] is True


def test_health_and_loopback() -> None:
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
