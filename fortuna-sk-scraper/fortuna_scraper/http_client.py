from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger("fortuna.http")


class HttpClient:
    def __init__(
        self,
        timeout: float = 20.0,
        max_retries: int = 3,
        backoff_base: float = 1.5,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self.client.close()

    def request_json(
        self,
        method: str,
        url: str,
        headers: dict | None = None,
        payload: dict | None = None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.request(
                    method,
                    url,
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                return response.json()
            except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                wait = self.backoff_base ** attempt
                logger.warning(
                    "request_failed",
                    extra={
                        "url": url,
                        "method": method,
                        "attempt": attempt,
                        "wait_seconds": wait,
                        "error": str(exc),
                    },
                )
                time.sleep(wait)
        if last_error:
            raise last_error
        raise RuntimeError("request_json failed without exception")
