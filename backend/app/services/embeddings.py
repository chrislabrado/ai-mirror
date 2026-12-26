"""Optional, lazy ChromaDB embedding store.

Nothing imports chromadb until a caller asks and ``CHROMA_ENABLED`` is true.
Only redacted, prompt-eligible text is embedded.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.config import settings
from app.core.redact import redact_obj, redact_text
from app.utils.logger import get_logger

log = get_logger(__name__)

_COLLECTION = "ai_mirror_messages"


def chroma_available() -> bool:
    return bool(settings.chroma_enabled)


@lru_cache(maxsize=1)
def _client():
    if not settings.chroma_enabled:
        raise RuntimeError("ChromaDB is disabled. Set CHROMA_ENABLED=true to index embeddings.")
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    return chromadb.PersistentClient(
        path=settings.chroma_persist_dir,
        settings=ChromaSettings(anonymized_telemetry=False, allow_reset=False),
    )


def get_collection():
    return _client().get_or_create_collection(name=_COLLECTION, metadata={"hnsw:space": "cosine"})


def upsert_messages(
    *,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict[str, Any]],
    embeddings: list[list[float]] | None = None,
) -> None:
    if not settings.chroma_enabled:
        return
    coll = get_collection()
    coll.upsert(
        ids=ids,
        documents=[redact_text(doc) for doc in documents],
        metadatas=[redact_obj(meta) for meta in metadatas],
        embeddings=embeddings,
    )


def query(
    *,
    text: str,
    top_k: int = 8,
    where: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not settings.chroma_enabled:
        return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
    coll = get_collection()
    return coll.query(query_texts=[redact_text(text)], n_results=top_k, where=where)


def dump_documents() -> list[str]:
    """Return stored documents — used by leak tests when Chroma is enabled."""
    if not settings.chroma_enabled:
        return []
    try:
        payload = get_collection().get()
    except Exception:  # noqa: BLE001
        return []
    docs = payload.get("documents") or []
    return [str(d) for d in docs]
