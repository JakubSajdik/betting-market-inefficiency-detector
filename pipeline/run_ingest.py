from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from time import monotonic
from typing import Any

from .mappers import chance, fortuna, synot
from .config import load_config
from .logging_utils import setup_logging
from .retry import RetryConfig, call_with_retries
from .storage import (
    DEFAULT_DB_PATH,
    connect,
    count_raw_items,
    init_db,
    insert_fetch_run_start,
    insert_odds_snapshot,
    insert_raw_blob,
    transaction,
    update_fetch_run_finish,
)
from .utils import isoformat_z, stable_json_dumps, utc_now

logger = logging.getLogger("pipeline.ingest")

BOOKS = {
    "fortuna": (fortuna.fetch_raw, fortuna.map_raw),
    "chance": (chance.fetch_raw, chance.map_raw),
    "synot": (synot.fetch_raw, synot.map_raw),
}


def _samples_path() -> Path:
    return Path(__file__).resolve().parent / "samples"


def _load_sample(book: str) -> Any:
    p = _samples_path() / f"{book}.json"
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save_sample(book: str, raw: Any) -> Path:
    pdir = _samples_path()
    pdir.mkdir(parents=True, exist_ok=True)
    p = pdir / f"{book}.json"
    with p.open("w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=True, indent=2, default=str)
    return p


def ingest_one(
    *,
    book: str,
    db_path: Path,
    use_sample: bool = False,
    save_sample: bool = False,
    fortuna_sports: list[str] | None = None,
) -> dict[str, Any]:
    if book not in BOOKS:
        raise ValueError(f"Unknown book: {book}")

    fetch_raw, map_raw = BOOKS[book]
    started_at = utc_now()
    fetched_at = started_at  # single timestamp for this snapshot

    cfg = load_config()
    conn = connect(db_path, busy_timeout_ms=cfg.sqlite_busy_timeout_ms)
    init_db(conn)

    run_id: int | None = None
    raw_obj: Any = None
    normalized = []
    err: str | None = None
    status = "ok"
    t0 = monotonic()

    try:
        # Persist "running" state even if extractor crashes later.
        with transaction(conn):
            run_id = insert_fetch_run_start(conn, book=book, started_at=started_at)

        logger.info("run_start", extra={"book": book, "run_id": run_id, "db_path": str(db_path)})

        if use_sample:
            raw_obj = _load_sample(book)
        else:
            retry_cfg = RetryConfig(
                max_attempts=cfg.extractor_max_attempts,
                backoff_base_s=cfg.extractor_backoff_base_s,
                backoff_cap_s=cfg.extractor_backoff_cap_s,
            )

            def _call() -> Any:
                if book == "fortuna":
                    return fetch_raw(sports=fortuna_sports)  # type: ignore[misc]
                return fetch_raw()  # type: ignore[misc]

            raw_obj = call_with_retries(
                _call,
                cfg=retry_cfg,
                on_retry=lambda attempt, sleep_s, exc: logger.warning(
                    "extractor_retry",
                    extra={
                        "book": book,
                        "run_id": run_id,
                        "attempt": int(attempt),
                        "sleep_seconds": round(float(sleep_s), 3),
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                ),
            )

        if save_sample:
            _save_sample(book, raw_obj)

        raw_count = count_raw_items(raw_obj)
        if raw_count > cfg.max_raw_items_per_run:
            raise ValueError(
                f"raw_count guardrail tripped: raw_count={raw_count} max_raw_items_per_run={cfg.max_raw_items_per_run}"
            )

        # Store raw payload even if mapping later fails (debuggability).
        raw_json_text = stable_json_dumps(raw_obj)
        with transaction(conn):
            insert_raw_blob(
                conn,
                book=book,
                fetched_at=fetched_at,
                raw_json_text=raw_json_text,
                max_chars=cfg.raw_blob_max_chars,
            )

        normalized = map_raw(raw_obj, fetched_at_utc=fetched_at)  # type: ignore[misc]
        if len(normalized) > cfg.max_normalized_rows_per_run:
            raise ValueError(
                "normalized_count guardrail tripped: "
                f"normalized_count={len(normalized)} max_normalized_rows_per_run={cfg.max_normalized_rows_per_run}"
            )
        with transaction(conn):
            insert_odds_snapshot(conn, normalized)
            update_fetch_run_finish(
                conn,
                run_id=run_id,
                finished_at=utc_now(),
                duration_seconds=monotonic() - t0,
                status="ok",
                error=None,
                raw_count=raw_count,
                normalized_count=len(normalized),
            )
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        err = f"{type(exc).__name__}: {exc}"
        logger.exception(
            "run_failed",
            extra={
                "book": book,
                "run_id": run_id,
                "raw_count": count_raw_items(raw_obj),
                "normalized_count": len(normalized) if normalized else 0,
                "duration_seconds": round(monotonic() - t0, 3),
            },
        )
        # Best-effort write failure status.
        if run_id is not None:
            try:
                with transaction(conn):
                    update_fetch_run_finish(
                        conn,
                        run_id=run_id,
                        finished_at=utc_now(),
                        duration_seconds=monotonic() - t0,
                        status="failed",
                        error=err,
                        raw_count=count_raw_items(raw_obj),
                        normalized_count=len(normalized) if normalized else 0,
                    )
            except Exception:
                logger.exception("failed_to_update_fetch_run", extra={"book": book, "run_id": run_id})
    finally:
        conn.close()

    return {
        "book": book,
        "status": status,
        "started_at": isoformat_z(started_at),
        "fetched_at": isoformat_z(fetched_at),
        "raw_count": count_raw_items(raw_obj),
        "normalized_count": len(normalized),
        "error": err,
        "run_id": run_id,
        "duration_seconds": round(monotonic() - t0, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest raw odds, normalize, store to SQLite.")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--book", choices=sorted(BOOKS.keys()), help="Ingest a single bookmaker.")
    g.add_argument("--all", action="store_true", help="Ingest all bookmakers sequentially.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite DB path (default: data/odds.db)")
    parser.add_argument("--use-sample", action="store_true", help="Use ./pipeline/samples/<book>.json instead of fetching upstream.")
    parser.add_argument("--save-sample", action="store_true", help="Save fetched raw payload into ./pipeline/samples/<book>.json")
    parser.add_argument(
        "--fortuna-sports",
        default="football",
        help="CSV sports list for Fortuna adapter (default: football).",
    )

    args = parser.parse_args(argv)
    db_path = Path(args.db)

    books = [args.book] if args.book else ["fortuna", "chance", "synot"]
    fortuna_sports = [s.strip() for s in (args.fortuna_sports or "").split(",") if s.strip()]

    cfg = load_config()
    setup_logging(level=cfg.log_level)

    print(f"db={db_path}")
    ok = True
    for b in books:
        print(f"\n== ingest book={b} ==")
        res = ingest_one(
            book=b,
            db_path=db_path,
            use_sample=bool(args.use_sample),
            save_sample=bool(args.save_sample),
            fortuna_sports=fortuna_sports if b == "fortuna" else None,
        )
        print(
            f"status={res['status']} raw={res['raw_count']} normalized={res['normalized_count']} "
            f"fetched_at={res['fetched_at']} run_id={res['run_id']} duration_s={res['duration_seconds']}"
        )
        logger.info(
            "run_summary",
            extra={
                "book": res["book"],
                "run_id": res["run_id"],
                "status": res["status"],
                "raw_count": res["raw_count"],
                "normalized_count": res["normalized_count"],
                "duration_seconds": res["duration_seconds"],
            },
        )
        if res["status"] != "ok":
            ok = False

    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

