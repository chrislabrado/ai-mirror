from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    app_env: Literal["local", "dev", "prod"] = "local"
    app_name: str = "Evidence Desk"
    app_version: str = "3.0.0"

    # --- Persistence ---
    data_dir: str = "./data"
    database_url: str = "sqlite+aiosqlite:///./data/ai_mirror.db"
    event_store_path: str = "./data/events.db"
    chroma_persist_dir: str = "./data/chroma"
    chroma_enabled: bool = False

    # --- Neo4j (opt-in; never on the default first-run path) ---
    neo4j_enabled: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "ai_mirror_local"

    # --- LLM ---
    llm_provider: Literal[
        "openai", "anthropic", "grok", "xai", "ollama", "claude_cli", "grok_cli"
    ] = "claude_cli"
    llm_model: str = ""
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    xai_api_key: str | None = None
    xai_base_url: str = "https://api.x.ai/v1"
    ollama_base_url: str = "http://localhost:11434"
    claude_cli_bin: str = "claude"
    grok_cli_bin: str = "grok"

    # --- Fable mode (tiered models) ---
    fable_mode: bool = False
    scaffold_model: str = ""
    hard_model: str = ""
    llm_max_concurrency: int = 3

    # --- Local ingestion ---
    ingest_allowed_roots: str = "~/.claude/projects:~/.openclaw/agents"

    # --- HTTP ---
    bind_host: str = "127.0.0.1"
    cors_origins: str = "http://localhost:5173,http://localhost:4173,http://127.0.0.1:5173"

    # --- Limits ---
    max_upload_mb: int = Field(default=512, description="Per-file upload cap.")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ingest_allowed_root_paths(self) -> list["Path"]:
        from pathlib import Path

        return [
            Path(p).expanduser().resolve()
            for p in self.ingest_allowed_roots.split(":")
            if p.strip()
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
