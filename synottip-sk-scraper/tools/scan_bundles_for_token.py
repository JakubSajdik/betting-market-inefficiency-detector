import json
import re
from pathlib import Path

import requests


def fetch(url: str) -> str:
    r = requests.get(
        url,
        timeout=60,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/121.0.0.0 Safari/537.36"
            ),
            "Accept": "*/*",
            "Referer": "https://sport.synottip.sk/",
        },
    )
    r.raise_for_status()
    return r.text


def main() -> int:
    report_path = Path("discovery_report.json")
    if not report_path.exists():
        raise SystemExit("discovery_report.json not found; run tools/discover_synottip.py first")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    urls = []
    for c in report.get("candidate_urls", []):
        u = c.get("url")
        if isinstance(u, str) and ("sport.synottip.sk/bundles/" in u or u.endswith(".ashx")):
            urls.append(u.strip())

    urls = list(dict.fromkeys(urls))  # unique preserve order
    print(f"[scan] candidate bundle urls: {len(urls)}")

    hits = {}
    for url in urls[:10]:
        print(f"[scan] fetching: {url}")
        try:
            txt = fetch(url)
        except Exception as e:  # noqa: BLE001
            hits[url] = {"error": repr(e)}
            continue

        Path("tools_cache").mkdir(exist_ok=True)
        out = Path("tools_cache") / re.sub(r"[^A-Za-z0-9_.-]+", "_", url)[:120]
        out.write_text(txt, encoding="utf-8", errors="ignore")

        # Search for interesting strings.
        patterns = [
            r"ApiSession",
            r"SportsBettingSessionService",
            r"SessionService",
            r"token",
            r"Token",
            r"serverGuid",
            r"SID",
            r"secureId",
            r"WithTokenCheck",
        ]
        found = {}
        for p in patterns:
            m = re.search(p, txt)
            if m:
                found[p] = m.start()
        hits[url] = found

    Path("bundle_scan_report.json").write_text(json.dumps(hits, indent=2), encoding="utf-8")
    print("[scan] wrote bundle_scan_report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

