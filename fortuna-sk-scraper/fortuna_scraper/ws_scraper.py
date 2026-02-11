from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from playwright.async_api import async_playwright

from fortuna_scraper import config

logger = logging.getLogger("fortuna.ws")


def _decode_stomp_payload(payload: str) -> Any | None:
    if "\n\n" not in payload:
        return None
    body = payload.split("\n\n", 1)[-1].strip("\x00").strip()
    if not body:
        return None
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return None


async def capture_ws_payloads(
    sport: str,
    headless: bool,
    capture_seconds: int,
) -> tuple[list[Any], str]:
    url = config.SPORT_URLS.get(sport, "")
    if not url:
        return [], ""

    payloads: list[Any] = []
    raw_frames: list[str] = []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await browser.new_context()
        page = await context.new_page()

        def attach_ws(ws):
            logger.info("ws_open", extra={"sport": sport, "url": ws.url})

            def _handle_data(data):
                if not data:
                    return
                if isinstance(data, str):
                    try:
                        payload = json.loads(data)
                        if isinstance(payload, list):
                            for item in payload:
                                _handle_data(item)
                        else:
                            payloads.append(payload)
                        return
                    except json.JSONDecodeError:
                        decoded = _decode_stomp_payload(data)
                        if decoded is not None:
                            payloads.append(decoded)
                            return
                        raw_frames.append(data)
                        return
                elif isinstance(data, dict):
                    payloads.append(data)
                elif isinstance(data, list):
                    for item in data:
                        _handle_data(item)

            def handle_frame(frame):
                if isinstance(frame, str):
                    _handle_data(frame)
                elif isinstance(frame, dict):
                    _handle_data(frame.get("payload"))
                elif isinstance(frame, list):
                    _handle_data(frame)

            ws.on("framereceived", handle_frame)
            ws.on("framesent", handle_frame)

        page.on("websocket", attach_ws)
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(capture_seconds)
        await page.close()
        await context.close()
        await browser.close()

    if not payloads and raw_frames:
        logger.info(
            "ws_raw_frames_captured",
            extra={"sport": sport, "count": len(raw_frames)},
        )
    return payloads, url


async def capture_ws_frames(
    sport: str,
    headless: bool,
    capture_seconds: int,
) -> tuple[list[str], str]:
    url = config.SPORT_URLS.get(sport, "")
    if not url:
        return [], ""

    frames: list[str] = []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await browser.new_context()
        page = await context.new_page()

        def attach_ws(ws):
            logger.info("ws_open", extra={"sport": sport, "url": ws.url})

            def handle_frame(frame):
                if isinstance(frame, str):
                    frames.append(frame)
                elif isinstance(frame, dict):
                    payload = frame.get("payload")
                    if isinstance(payload, str):
                        frames.append(payload)
                    elif isinstance(payload, list):
                        for item in payload:
                            if isinstance(item, str):
                                frames.append(item)
                elif isinstance(frame, list):
                    for item in frame:
                        if isinstance(item, str):
                            frames.append(item)

            ws.on("framereceived", handle_frame)
            ws.on("framesent", handle_frame)

        page.on("websocket", attach_ws)
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(capture_seconds)
        await page.close()
        await context.close()
        await browser.close()

    return frames, url


def select_recent_payloads(payloads: list[Any]) -> list[Any]:
    return [payload for payload in payloads if payload]


def build_scraped_at() -> str:
    return datetime.now(timezone.utc).isoformat()
