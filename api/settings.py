from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    odds_db_path: str | None = None  # ODDS_DB_PATH
    odds_enable_indexes: bool = True  # ODDS_ENABLE_INDEXES
    odds_book_online_within_minutes: int = 90  # ODDS_BOOK_ONLINE_WITHIN_MINUTES
    odds_excluded_books: str | None = None  # ODDS_EXCLUDED_BOOKS (comma-separated)

    def excluded_books_set(self) -> set[str]:
        if not self.odds_excluded_books or not str(self.odds_excluded_books).strip():
            return set()
        parts = [p.strip() for p in str(self.odds_excluded_books).split(",")]
        return {p for p in parts if p}

    def resolved_db_path(self) -> Path:
        if self.odds_db_path and str(self.odds_db_path).strip():
            return Path(self.odds_db_path).expanduser()

        # Auto-detect in repo layout.
        repo_root = Path(__file__).resolve().parents[1]
        demo = repo_root / "data" / "demo_odds.db"
        if demo.exists():
            return demo
        return repo_root / "data" / "odds.db"


settings = Settings()

