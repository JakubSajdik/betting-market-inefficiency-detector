import argparse
import re
from urllib.parse import urljoin

from curl_cffi import requests


def _extract_bundle_urls(html: str, base_url: str) -> list[str]:
    script_srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
    link_preloads = re.findall(r'<link[^>]+as="script"[^>]+href="([^"]+)"', html)
    urls = [urljoin(base_url, u) for u in (script_srcs + link_preloads)]
    seen: set[str] = set()
    return [u for u in urls if not (u in seen or seen.add(u))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="https://chance.sk/", help="Site base URL")
    ap.add_argument("--needle", required=True, help="Substring to find in JS bundles")
    ap.add_argument("--max-bundles", type=int, default=40, help="Max JS bundles to scan")
    args = ap.parse_args()

    html = requests.get(args.base_url, impersonate="chrome120", timeout=30).text
    bundles = _extract_bundle_urls(html, args.base_url)[: args.max_bundles]
    print("bundles:", len(bundles))

    hits: list[str] = []
    for u in bundles:
        try:
            js = requests.get(u, impersonate="chrome120", timeout=60).text
        except Exception as e:  # noqa: BLE001
            print("WARN fetch failed:", u, "->", repr(e))
            continue
        if args.needle in js:
            hits.append(u)
            print("HIT:", u)

    if not hits:
        print("No hits.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
