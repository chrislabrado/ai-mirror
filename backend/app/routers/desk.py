"""Evidence Desk API used by the Electron shell and the web preview."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.ingest import start_ingest
from app.core.redact import redact_obj
from app.core.store import get_store
from app.lenses.registry import list_lenses

router = APIRouter(prefix="/desk", tags=["desk"])


class RegisterSourceRequest(BaseModel):
    source_id: str
    kind: str = "path"
    label: str
    path: str


class IngestStartRequest(BaseModel):
    source_id: str


class RunStartRequest(BaseModel):
    lens_ids: list[str] | None = None
    fable: bool | None = None


class SettingsPatch(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.post("/sources/register")
async def register_source(payload: RegisterSourceRequest) -> dict[str, Any]:
    """Register a source path. Electron main is the only intended caller."""
    store = get_store()
    record = store.register_source(payload.source_id, payload.kind, payload.label, payload.path)
    return redact_obj(record)


@router.get("/sources")
async def list_sources() -> dict[str, Any]:
    return {"items": get_store().list_sources()}


@router.post("/ingest/start")
async def ingest_start(payload: IngestStartRequest) -> dict[str, Any]:
    try:
        job = start_ingest(payload.source_id, background=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return redact_obj(job)


@router.get("/ingest/progress/{job_id}")
async def ingest_progress(job_id: str) -> dict[str, Any]:
    job = get_store().get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown ingest job.")
    return job


@router.get("/corpus/summary")
async def corpus_summary() -> dict[str, Any]:
    return get_store().summary()


@router.get("/lenses")
async def lenses() -> dict[str, Any]:
    return {"items": list_lenses()}


@router.post("/run/start")
async def run_start(payload: RunStartRequest) -> dict[str, Any]:
    from app.analysis.runner import run_lenses

    return await run_lenses(payload.lens_ids, fable=payload.fable)


@router.get("/run/{run_id}")
async def run_get(run_id: str) -> dict[str, Any]:
    run = get_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Unknown run.")
    return run


@router.get("/findings")
async def findings_list(run_id: str | None = None) -> dict[str, Any]:
    return {"items": get_store().list_findings(run_id)}


@router.get("/settings")
async def settings_get() -> dict[str, Any]:
    store = get_store()
    return {
        "tour.dismissed": bool(store.get_setting("tour.dismissed", False)),
        "theme": store.get_setting("theme", "paper"),
        "first_run_complete": bool(store.get_setting("first_run_complete", False)),
    }


@router.post("/settings")
async def settings_set(payload: SettingsPatch) -> dict[str, Any]:
    store = get_store()
    for key, value in payload.values.items():
        store.set_setting(key, value)
    return await settings_get()


@router.post("/tour/complete")
async def tour_complete() -> dict[str, Any]:
    store = get_store()
    store.set_setting("tour.dismissed", True)
    return {"tour.dismissed": True}
