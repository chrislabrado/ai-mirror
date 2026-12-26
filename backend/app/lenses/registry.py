"""Load data-driven lens definitions from YAML/JSON."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

LENS_DIR = Path(__file__).resolve().parent

REQUIRED_LENS_IDS = (
    "director_load",
    "loop_health",
    "delegation_tooling",
    "verification_qa",
    "approval_boundaries",
    "context_engineering",
    "handoff_fidelity",
    "sycophancy",
    "pendulum_overcorrection",
    "unrealized_opportunities",
)


def _load_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
    else:
        import yaml

        data = yaml.safe_load(text)
    if not isinstance(data, dict) or not data.get("id"):
        raise ValueError(f"Invalid lens definition: {path}")
    data.setdefault("requires_event_id_citations", True)
    return data


@lru_cache(maxsize=1)
def load_lenses() -> dict[str, dict[str, Any]]:
    lenses: dict[str, dict[str, Any]] = {}
    for path in sorted(LENS_DIR.glob("*.yaml")) + sorted(LENS_DIR.glob("*.json")):
        if path.name.startswith("_"):
            continue
        lens = _load_file(path)
        lenses[str(lens["id"])] = lens
    missing = [lid for lid in REQUIRED_LENS_IDS if lid not in lenses]
    if missing:
        raise RuntimeError(f"Lens registry missing: {', '.join(missing)}")
    return lenses


def get_lens(lens_id: str) -> dict[str, Any]:
    lenses = load_lenses()
    if lens_id not in lenses:
        raise KeyError(lens_id)
    return lenses[lens_id]


def list_lenses() -> list[dict[str, Any]]:
    return [
        {
            "id": lens["id"],
            "title": lens.get("title") or lens["id"],
            "summary": lens.get("summary") or "",
            "requires_event_id_citations": bool(lens.get("requires_event_id_citations", True)),
        }
        for lens in load_lenses().values()
    ]
