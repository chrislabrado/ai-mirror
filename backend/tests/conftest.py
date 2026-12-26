from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def event_store(tmp_path: Path):
    from app.core.store import EventStore, reset_store

    store = EventStore(tmp_path / "events.db")
    reset_store(store)
    yield store
    store.close()
    reset_store(None)
