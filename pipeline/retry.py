from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class RetryConfig:
    max_attempts: int
    backoff_base_s: float
    backoff_cap_s: float


def call_with_retries(
    fn: Callable[[], T],
    *,
    cfg: RetryConfig,
    on_retry: Callable[[int, float, Exception], None] | None = None,
) -> T:
    """
    Retry wrapper intended ONLY for extractor calls (network / upstream brittleness).
    """

    last_exc: Exception | None = None
    for attempt in range(1, int(cfg.max_attempts) + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt >= int(cfg.max_attempts):
                break
            # Exponential backoff with a little jitter.
            sleep_s = min(float(cfg.backoff_cap_s), float(cfg.backoff_base_s) * (2 ** (attempt - 1)))
            sleep_s = sleep_s + random.random() * 0.2
            if on_retry is not None:
                on_retry(attempt, sleep_s, exc)
            time.sleep(sleep_s)
    assert last_exc is not None  # for type-checkers
    raise last_exc

