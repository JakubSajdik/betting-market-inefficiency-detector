from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Literal

from curl_cffi import requests


Json = dict[str, Any] | list[Any]


@dataclass(frozen=True)
class UpstreamError(Exception):
    message: str
    status_code: int | None = None
    url: str | None = None
    body_snippet: str | None = None

    def __str__(self) -> str:  # pragma: no cover
        parts = [self.message]
        if self.status_code is not None:
            parts.append(f"status={self.status_code}")
        if self.url:
            parts.append(f"url={self.url}")
        return " ".join(parts)


class ChanceHttpClient:
    """
    Thin wrapper around curl_cffi (browser TLS impersonation) + retries.

    We keep the client stateless at the call boundary: each fetch_* starts a new
    session and initializes it (init-web) so it can be retried safely.
    """

    def __init__(
        self,
        base_url: str = "https://www.chance.sk",
        impersonate: str = "chrome120",
        timeout_seconds: float = 30.0,
        max_retries: int = 4,
        backoff_base_seconds: float = 0.6,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.impersonate = impersonate
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = int(max_retries)
        self.backoff_base_seconds = float(backoff_base_seconds)

    def _new_session(self) -> requests.Session:
        s = requests.Session()
        s.impersonate = self.impersonate
        s.headers.update(
            {
                "Accept": "application/json",
                "Accept-Language": "sk-SK,sk;q=0.9,en;q=0.8",
                "Referer": "https://www.chance.sk/",
                "Origin": "https://www.chance.sk",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/121.0.0.0 Safari/537.36"
                ),
            }
        )
        return s

    def _init_web(self, s: requests.Session) -> None:
        # This endpoint sets required cookies (JSESSIONID, cf cookies, etc.).
        url = f"{self.base_url}/rest/common/v1/init-web"
        r = s.post(
            url,
            json={"parameters": [], "restartSession": False, "consents": []},
            timeout=self.timeout_seconds,
        )
        if r.status_code >= 400:
            raise UpstreamError(
                "init-web failed",
                status_code=r.status_code,
                url=url,
                body_snippet=r.text[:500],
            )

    def request_json(
        self,
        method: Literal["GET", "POST"],
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any | None = None,
    ) -> Json:
        """
        Retries on transient failures / Cloudflare mitigation responses.
        """
        url = f"{self.base_url}{path}"

        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            s = self._new_session()
            try:
                self._init_web(s)

                if method == "GET":
                    r = s.get(url, params=params, timeout=self.timeout_seconds)
                else:
                    r = s.post(url, params=params, json=json_body, timeout=self.timeout_seconds)

                ct = (r.headers.get("content-type") or "").lower()

                if r.status_code >= 400:
                    raise UpstreamError(
                        "upstream request failed",
                        status_code=r.status_code,
                        url=url,
                        body_snippet=r.text[:800],
                    )
                if "application/json" not in ct:
                    raise UpstreamError(
                        "unexpected content-type from upstream",
                        status_code=r.status_code,
                        url=url,
                        body_snippet=r.text[:800],
                    )
                return r.json()
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt >= self.max_retries:
                    break

                # Exponential backoff with a little jitter.
                sleep_s = (self.backoff_base_seconds * (2**attempt)) + random.random() * 0.15
                time.sleep(sleep_s)

        if isinstance(last_err, UpstreamError):
            raise last_err
        raise UpstreamError("upstream request failed (unknown)", url=url) from last_err
