from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import httpx
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter


@dataclass(frozen=True)
class HttpClientConfig:
    timeout_s: float = 30.0
    max_attempts: int = 4


class UpstreamError(RuntimeError):
    pass


class HttpClient:
    def __init__(self, config: Optional[HttpClientConfig] = None) -> None:
        self.config = config or HttpClientConfig()
        self._client = httpx.Client(
            timeout=httpx.Timeout(self.config.timeout_s, connect=self.config.timeout_s),
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Accept-Language": "sk-SK,sk;q=0.9,en-US;q=0.8,en;q=0.7",
                "Origin": "https://sport.synottip.sk",
                "Referer": "https://sport.synottip.sk/",
            },
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def get(self, url: str) -> httpx.Response:
        for attempt in Retrying(
            retry=retry_if_exception_type((httpx.TimeoutException, httpx.TransportError)),
            stop=stop_after_attempt(self.config.max_attempts),
            wait=wait_exponential_jitter(initial=0.3, max=4.0),
            reraise=True,
        ):
            with attempt:
                return self._client.get(url)
        raise AssertionError("unreachable")

    def post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in Retrying(
            retry=retry_if_exception_type((httpx.TimeoutException, httpx.TransportError)),
            stop=stop_after_attempt(self.config.max_attempts),
            wait=wait_exponential_jitter(initial=0.3, max=4.0),
            reraise=True,
        ):
            with attempt:
                r = self._client.post(url, json=payload)
                if r.status_code >= 400:
                    raise UpstreamError(f"Upstream {r.status_code} for {url}")
                try:
                    return r.json()
                except Exception as e:  # noqa: BLE001
                    raise UpstreamError(f"Invalid JSON from upstream: {url}") from e
        raise AssertionError("unreachable")

