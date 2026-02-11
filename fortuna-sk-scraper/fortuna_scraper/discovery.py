from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright

from fortuna_scraper import config

logger = logging.getLogger("fortuna.discovery")


@dataclass
class EndpointCandidate:
    sport: str
    url: str
    method: str
    status: int
    content_type: str | None
    request_headers: dict[str, str]
    response_shape: dict[str, Any]


def _summarize_json(payload: Any, depth: int = 2) -> dict[str, Any]:
    if depth <= 0:
        return {"type": type(payload).__name__}
    if isinstance(payload, dict):
        return {
            "type": "object",
            "keys": sorted(payload.keys()),
        }
    if isinstance(payload, list):
        sample = payload[0] if payload else None
        return {
            "type": "array",
            "length": len(payload),
            "item": _summarize_json(sample, depth - 1) if sample is not None else None,
        }
    return {"type": type(payload).__name__, "value": str(payload)[:100]}


def _filter_headers(headers: dict[str, str]) -> dict[str, str]:
    filtered = {}
    for key, value in headers.items():
        if key.lower() in {"cookie", "authorization"}:
            continue
        filtered[key] = value
    return filtered


async def discover_endpoints(
    sports: list[str],
    headless: bool,
    output_dir: Path,
) -> list[EndpointCandidate]:
    output_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[EndpointCandidate] = []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await browser.new_context()

        for sport in sports:
            url = config.SPORT_URLS.get(sport)
            if not url:
                logger.warning("missing_sport_url", extra={"sport": sport})
                continue

            page = await context.new_page()

            async def handle_response(response):
                try:
                    request = response.request
                    content_type = response.headers.get("content-type", "")
                    if "json" not in content_type:
                        return
                    payload = await response.json()
                    candidate = EndpointCandidate(
                        sport=sport,
                        url=request.url,
                        method=request.method,
                        status=response.status,
                        content_type=content_type,
                        request_headers=_filter_headers(request.headers),
                        response_shape=_summarize_json(payload),
                    )
                    candidates.append(candidate)
                except Exception:
                    return

            page.on("response", handle_response)
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(4)
            except Exception as exc:
                logger.warning(
                    "page_goto_failed",
                    extra={"sport": sport, "url": url, "error": str(exc)},
                )
            await page.close()

        await context.close()
        await browser.close()

    return candidates


def write_discovery_report(
    candidates: list[EndpointCandidate],
    output_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = output_dir / f"discovery_report_{timestamp}.json"
    md_path = output_dir / f"discovery_report_{timestamp}.md"

    data = [candidate.__dict__ for candidate in candidates]
    report_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    lines = ["# Discovery Report", ""]
    for candidate in candidates:
        lines.extend(
            [
                f"## {candidate.sport}",
                f"- URL: {candidate.url}",
                f"- Method: {candidate.method}",
                f"- Status: {candidate.status}",
                f"- Content-Type: {candidate.content_type}",
                f"- Headers: {json.dumps(candidate.request_headers)}",
                f"- Shape: {json.dumps(candidate.response_shape)}",
                "",
            ]
        )
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


async def extract_page_state(page) -> Any | None:
    for handle in await page.query_selector_all("script[type='application/json']"):
        text = await handle.inner_text()
        if not text:
            continue
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            continue

    for candidate in ["__NUXT__", "__NEXT_DATA__", "__INITIAL_STATE__"]:
        try:
            payload = await page.evaluate(
                f"""() => window.{candidate} || null"""
            )
            if payload:
                return payload
        except Exception:
            continue

    html = await page.content()
    match = re.search(r"__INITIAL_STATE__\\s*=\\s*(\\{.*?\\});", html)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            return None
    return None


async def fetch_page_state(
    sport: str,
    headless: bool,
) -> tuple[Any | None, str]:
    url = config.SPORT_URLS.get(sport, "")
    if not url:
        return None, ""

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto(url, wait_until="networkidle")
        await asyncio.sleep(2)
        payload = await extract_page_state(page)
        await page.close()
        await context.close()
        await browser.close()
    return payload, url
