from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_float(name: str, default: float) -> float:
    v = os.getenv(name)
    if v is None or not v.strip():
        return float(default)
    return float(v.strip())


def _env_int(name: str, default: int) -> int:
    v = os.getenv(name)
    if v is None or not v.strip():
        return int(default)
    return int(v.strip())


def _env_str(name: str, default: str) -> str:
    v = os.getenv(name)
    if v is None or not v.strip():
        return default
    return v.strip()


@dataclass(frozen=True)
class PipelineConfig:
    """
    Central knobs for the normalization + ingestion pipeline.

    Keep these conservative: extractors are untrusted inputs and upstreams can
    hang / slow down / return garbage.
    """

    # Logging
    log_level: str = "INFO"

    # SQLite
    db_path: Path = Path("data") / "odds.db"
    sqlite_busy_timeout_ms: int = 15_000

    # Extractor call wrapper retries (pipeline-level only).
    extractor_max_attempts: int = 3
    extractor_backoff_base_s: float = 0.7
    extractor_backoff_cap_s: float = 8.0

    # Raw blob truncation (prevents runaway DB growth).
    raw_blob_max_chars: int = 2_000_000

    # Guardrails to prevent pathological upstream payloads from exploding
    # memory/DB usage. These are intentionally high; tune via env vars if needed.
    max_raw_items_per_run: int = 200_000
    max_normalized_rows_per_run: int = 200_000


def load_config() -> PipelineConfig:
    """
    Load config from environment variables.

    Intentionally minimal: this repo runs as scripts, not a long-running service.
    """

    return PipelineConfig(
        log_level=_env_str("PIPELINE_LOG_LEVEL", "INFO"),
        db_path=Path(_env_str("PIPELINE_DB_PATH", str(Path("data") / "odds.db"))),
        sqlite_busy_timeout_ms=_env_int("PIPELINE_SQLITE_BUSY_TIMEOUT_MS", 15_000),
        extractor_max_attempts=_env_int("PIPELINE_EXTRACTOR_MAX_ATTEMPTS", 3),
        extractor_backoff_base_s=_env_float("PIPELINE_EXTRACTOR_BACKOFF_BASE_S", 0.7),
        extractor_backoff_cap_s=_env_float("PIPELINE_EXTRACTOR_BACKOFF_CAP_S", 8.0),
        raw_blob_max_chars=_env_int("PIPELINE_RAW_BLOB_MAX_CHARS", 2_000_000),
        max_raw_items_per_run=_env_int("PIPELINE_MAX_RAW_ITEMS_PER_RUN", 200_000),
        max_normalized_rows_per_run=_env_int("PIPELINE_MAX_NORMALIZED_ROWS_PER_RUN", 200_000),
    )

