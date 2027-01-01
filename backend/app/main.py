from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, ORJSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.core.store import get_store
from app.database import init_db
from app.routers import (
    chat,
    dashboard,
    desk,
    export_guide,
    focus_lens,
    graph,
    history,
    ingest,
    insights,
    reports,
    temporal,
)
from app.utils.logger import configure_logging, get_logger

log = get_logger(__name__)

_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


class LoopbackOnlyMiddleware(BaseHTTPMiddleware):
    """Reject any client that is not on the local loopback interface."""

    async def dispatch(self, request: Request, call_next):
        client = request.client.host if request.client else ""
        if client not in _LOOPBACK:
            return JSONResponse({"detail": "Loopback only."}, status_code=403)
        return await call_next(request)


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    log.info("evidence_desk.startup", extra={"env": settings.app_env, "version": settings.app_version})
    await init_db()
    get_store()
    yield
    log.info("evidence_desk.shutdown")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Local-first Evidence Desk. Findings publish only with backend-verified "
        "quotes citing real event IDs, then survive an independent critic pass."
    ),
    default_response_class=ORJSONResponse,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(LoopbackOnlyMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["meta"])
@app.get("/healthz", tags=["meta"])
async def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


app.include_router(chat.router)
app.include_router(dashboard.router)
app.include_router(desk.router)
app.include_router(export_guide.router)
app.include_router(focus_lens.router)
app.include_router(graph.router)
app.include_router(history.router)
app.include_router(ingest.router)
app.include_router(insights.router)
app.include_router(reports.router)
app.include_router(temporal.router)
