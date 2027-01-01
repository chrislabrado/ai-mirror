"""Deprecated import path. Use app.adapters.local_sources."""
from app.adapters.local_sources import run_local_ingestion, run_remote_ingestion

__all__ = ["run_local_ingestion", "run_remote_ingestion"]

