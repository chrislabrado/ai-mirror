from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.adapters.local_sources import run_local_ingestion
from app.schemas.ingest import IngestResponse, RemoteIngestRequest, SourceSlug
from app.services.ingestion.pipeline import run_ingestion

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("", response_model=IngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_archive(
    file: UploadFile = File(..., description="Exported archive (zip / json / md)."),
    source: SourceSlug = Form("auto"),
    label: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
) -> IngestResponse:
    """Accept an exported conversation archive and run the ingestion pipeline.

    Supported sources: chatgpt, claude, grok, gemini, perplexity, local, auto.
    """
    if file.filename is None:
        raise HTTPException(status_code=400, detail="Missing filename.")
    try:
        result = await run_ingestion(db=db, upload=file, source=source, label=label)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.post("/local", response_model=IngestResponse, status_code=status.HTTP_201_CREATED)
@router.post("/remote", response_model=IngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_local(
    request: RemoteIngestRequest,
    db: AsyncSession = Depends(get_db),
) -> IngestResponse:
    """Ingest conversation files directly from an allowed local root.

    Connectors: claude_code (~/.claude/projects), openclaw (~/.openclaw/agents),
    grokbot, path (explicit directory — must be inside an allowed ingest root).
    """
    try:
        result = await run_local_ingestion(
            db=db,
            connector=request.connector,
            path=request.path,
            since=request.since,
            limit=request.limit,
            label=request.label,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result
