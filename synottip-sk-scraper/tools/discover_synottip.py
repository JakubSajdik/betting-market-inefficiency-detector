import json
import re
import sys
from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urljoin, urlparse

import requests


DEFAULT_BASE_URL = "https://sport.synottip.sk/"


@dataclass(frozen=True)
class CandidateEndpoint:
    url: str
    kind: str  # script_src | link_href | inline_url | api_path
    note: str = ""


def _norm_url(base_url: str, maybe_url: str) -> Optional[str]:
    if not maybe_url:
        return None
    # Decode common HTML escapes
    maybe_url = maybe_url.replace("&amp;", "&")
    if maybe_url.startswith("//"):
        maybe_url = "https:" + maybe_url
    if maybe_url.startswith("/"):
        return urljoin(base_url, maybe_url)
    if maybe_url.startswith("http://") or maybe_url.startswith("https://"):
        return maybe_url
    return None


def _uniq_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for x in items:
        if x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out


def fetch_html(url: str) -> str:
    r = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/121.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "sk-SK,sk;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    )
    r.raise_for_status()
    return r.text


def extract_candidates(base_url: str, html: str) -> list[CandidateEndpoint]:
    cands: list[CandidateEndpoint] = []

    # Script bundles often contain API base URLs.
    for src in re.findall(r'<script[^>]+src="([^"]+)"', html, flags=re.I):
        u = _norm_url(base_url, src)
        if u:
            cands.append(CandidateEndpoint(url=u, kind="script_src"))

    # CSS/link tags sometimes reference assets on another host.
    for href in re.findall(r'<link[^>]+href="([^"]+)"', html, flags=re.I):
        u = _norm_url(base_url, href)
        if u:
            cands.append(CandidateEndpoint(url=u, kind="link_href"))

    # Inline absolute URLs in HTML.
    for u in re.findall(r"https?://[^\s\"']+", html, flags=re.I):
        # Trim common trailing punctuation.
        u = u.rstrip(");,")
        cands.append(CandidateEndpoint(url=u, kind="inline_url"))

    # Relative API-ish paths.
    for p in re.findall(r'(["\'])(/[^"\']+)\1', html):
        path = p[1]
        if any(seg in path.lower() for seg in ["/api/", "graphql", "socket", "ws", "feed", "offer", "odds"]):
            u = _norm_url(base_url, path)
            if u:
                cands.append(CandidateEndpoint(url=u, kind="api_path"))

    # Next.js page state (if present) can contain endpoints.
    m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, flags=re.I | re.S)
    if m:
        cands.append(CandidateEndpoint(url="__NEXT_DATA__", kind="page_state", note=f"len={len(m.group(1))}"))

    return cands


def fetch_text(url: str) -> str:
    r = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/121.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Accept-Language": "sk-SK,sk;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": DEFAULT_BASE_URL,
        },
    )
    r.raise_for_status()
    return r.text


def scan_js_for_endpoints(js_text: str) -> dict[str, list[str]]:
    # Lightweight heuristics: find URL strings and common API paths.
    urls = re.findall(r"https?://[^\s\"']+", js_text)
    paths = re.findall(r"\/api\/[A-Za-z0-9_\-\/]+", js_text)
    graph = re.findall(r"graphql", js_text, flags=re.I)
    wss = re.findall(r"wss?:\/\/[^\s\"']+", js_text, flags=re.I)
    return {
        "urls": _uniq_keep_order([u.rstrip(");,") for u in urls])[:200],
        "paths": _uniq_keep_order(paths)[:200],
        "has_graphql": ["yes"] if graph else [],
        "wss": _uniq_keep_order([u.rstrip(");,") for u in wss])[:50],
    }


def main() -> int:
    base_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE_URL

    print(f"[discovery] fetching HTML: {base_url}")
    html = fetch_html(base_url)
    open("discovery_homepage.html", "w", encoding="utf-8").write(html)
    print(f"[discovery] wrote discovery_homepage.html ({len(html)} bytes)")

    cands = extract_candidates(base_url, html)
    print(f"[discovery] candidates: {len(cands)}")

    # Keep unique URLs, stable order.
    uniq_urls = _uniq_keep_order([c.url for c in cands if c.url != "__NEXT_DATA__"])
    # Prefer JS bundles to scan first.
    js_urls = [u for u in uniq_urls if urlparse(u).path.endswith(".js")]

    report: dict[str, object] = {
        "base_url": base_url,
        "candidate_urls": [{"url": c.url, "kind": c.kind, "note": c.note} for c in cands],
        "js_scans": {},
    }

    # Scan up to N JS bundles to keep it quick.
    for js_url in js_urls[:10]:
        try:
            print(f"[discovery] fetching JS: {js_url}")
            js_text = fetch_text(js_url)
            report["js_scans"][js_url] = scan_js_for_endpoints(js_text)
        except Exception as e:  # noqa: BLE001
            report["js_scans"][js_url] = {"error": repr(e)}

    # Also download and inspect the main React app bundle (it contains the
    # upstream service URLs and method names we need for odds extraction).
    app_bundle = None
    for u in uniq_urls:
        if "/reactw/js/app.min.js" in u:
            app_bundle = u.strip()
            break
    if app_bundle:
        try:
            print(f"[discovery] downloading app bundle: {app_bundle}")
            try:
                app_text = fetch_text(app_bundle)
                open("discovery_app.min.js", "w", encoding="utf-8").write(app_text)
            except Exception:
                # DNS hiccups happen; fall back to a previously-downloaded file.
                app_text = open("discovery_app.min.js", "r", encoding="utf-8", errors="ignore").read()
            report["app_bundle_url"] = app_bundle
            report["app_bundle_len"] = len(app_text)

            # Extract template-literal method calls of form:
            # axios.post(`${svcBase}/MethodName`, { ... })
            # The variable name is minified, so capture any `${<ident>}/<Method>`.
            var_and_method = re.findall(
                r"\$\{([A-Za-z_$][A-Za-z0-9_$]*)\}/([A-Za-z0-9_]+)",
                app_text,
            )
            # Heuristic: keep methods that look like service calls.
            methods = sorted({m for _, m in var_and_method if m[0].isalpha()})
            report["sportsbettingservice_methods"] = methods
            report["sportsbettingservice_method_vars"] = sorted({v for v, _ in var_and_method})

            # Keep some raw call snippets to reverse-engineer payloads.
            snippets: dict[str, list[str]] = {}
            for m in methods:
                # Capture up to 3 snippets per method.
                # Search snippets by any var name; easiest is to match the method itself.
                patt = f"/{m}"
                pos = 0
                while True:
                    idx = app_text.find(patt, pos)
                    if idx < 0:
                        break
                    start = max(0, idx - 120)
                    end = min(len(app_text), idx + 600)
                    snippets.setdefault(m, [])
                    if len(snippets[m]) < 3:
                        snippets[m].append(app_text[start:end])
                    pos = idx + len(patt)
            report["sportsbettingservice_call_snippets"] = snippets
        except Exception as e:  # noqa: BLE001
            report["app_bundle_error"] = repr(e)

    with open("discovery_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=True, indent=2)
    print("[discovery] wrote discovery_report.json")

    # Print a small human summary: top URL/path hits across JS.
    all_urls: list[str] = []
    all_paths: list[str] = []
    all_wss: list[str] = []
    has_graphql = False
    for scan in report["js_scans"].values():
        if not isinstance(scan, dict):
            continue
        if scan.get("has_graphql"):
            has_graphql = True
        all_urls.extend(scan.get("urls", []) or [])
        all_paths.extend(scan.get("paths", []) or [])
        all_wss.extend(scan.get("wss", []) or [])

    all_urls = _uniq_keep_order(all_urls)
    all_paths = _uniq_keep_order(all_paths)
    all_wss = _uniq_keep_order(all_wss)

    print(f"[discovery] graphql_hint={has_graphql}")
    print("[discovery] sample absolute urls:")
    for u in all_urls[:30]:
        print(" ", u)
    print("[discovery] sample /api/ paths:")
    for p in all_paths[:50]:
        print(" ", p)
    if all_wss:
        print("[discovery] sample websocket urls:")
        for u in all_wss[:20]:
            print(" ", u)

    svc_methods = report.get("sportsbettingservice_methods") or []
    if svc_methods:
        print(f"[discovery] SportsBettingService.svc methods (count={len(svc_methods)}):")
        for m in svc_methods[:120]:
            print(" ", m)
        if len(svc_methods) > 120:
            print("  ...")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

