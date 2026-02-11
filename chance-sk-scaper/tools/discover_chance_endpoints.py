import re
from urllib.parse import urljoin

from curl_cffi import requests


def main() -> int:
    base_url = "https://chance.sk/"
    r = requests.get(
        base_url,
        impersonate="chrome120",
        timeout=30,
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "sk-SK,sk;q=0.9,en;q=0.8",
        },
    )
    print("GET", base_url, "->", r.status_code, r.headers.get("content-type"))
    r.raise_for_status()
    html = r.text

    # Next.js emits absolute URLs to its JS chunks on tipsport.org (as of today).
    script_srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
    link_preloads = re.findall(r'<link[^>]+as="script"[^>]+href="([^"]+)"', html)
    urls = []
    for u in script_srcs + link_preloads:
        urls.append(urljoin(base_url, u))

    # De-dupe while keeping order.
    seen = set()
    urls = [u for u in urls if not (u in seen or seen.add(u))]

    print("\nJS URLs found:", len(urls))
    for u in urls[:50]:
        print(" ", u)
    if len(urls) > 50:
        print(" ...")

    # Fetch a few bundles and look for obvious API base paths / endpoints.
    # Heuristics: "graphql", "/api/", "/rest/", "offer", "odds", "prematch", "sport", "match".
    interesting = [
        "graphql",
        "/api/",
        "/rest/",
        "offer",
        "odds",
        "prematch",
        "pre-match",
        "sport",
        "match",
        "events",
    ]
    api_hits: list[str] = []

    for u in urls[:12]:
        try:
            js = requests.get(u, impersonate="chrome120", timeout=30).text
        except Exception as e:  # noqa: BLE001
            print("\nWARN bundle fetch failed:", u, "->", repr(e))
            continue

        found = [k for k in interesting if k.lower() in js.lower()]
        if found:
            print("\nBundle:", u)
            print(" matched:", ", ".join(found))

            # Pull out URL-like strings that look like endpoints (heuristic).
            # Keep duplicates for now; we'll de-dupe later.
            api_hits.extend(re.findall(r"https?://[A-Za-z0-9./:_?&=%-]+", js))
            api_hits.extend(re.findall(r"/[A-Za-z0-9._~/-]{3,200}", js))

            # Also extract common REST path patterns more precisely.
            api_hits.extend(re.findall(r"/rest/[A-Za-z0-9._/-]{3,200}", js))
            api_hits.extend(re.findall(r"/graphql[^\"'\\s]{0,120}", js))

    # De-dupe and print the most likely candidates.
    api_hits = [
        h
        for h in api_hits
        if any(
            x in h.lower()
            for x in (
                "/rest/",
                "/api/",
                "graphql",
                "offer",
                "odds",
                "prematch",
                "match",
                "event",
            )
        )
    ]
    api_seen: set[str] = set()
    api_hits = [h for h in api_hits if not (h in api_seen or api_seen.add(h))]

    print("\nCandidate endpoint strings (heuristic):", len(api_hits))
    for h in api_hits[:200]:
        print(" ", h)
    if len(api_hits) > 200:
        print(" ...")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
