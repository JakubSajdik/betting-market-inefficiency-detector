import json
import re
from typing import Any

from curl_cffi import requests


def _find_next_data(html: str) -> dict[str, Any] | None:
    # Next.js usually embeds: <script id="__NEXT_DATA__" type="application/json">...</script>
    m = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, flags=re.DOTALL)
    if not m:
        return None
    raw = m.group(1).strip()
    return json.loads(raw)


def main() -> int:
    url = "https://chance.sk/"
    html = requests.get(url, impersonate="chrome120", timeout=30).text
    data = _find_next_data(html)
    if not data:
        print("No __NEXT_DATA__ found")
        return 1

    # Print only a small relevant subset: any keys that look like config/env.
    def walk(obj: Any, path: str = "") -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else str(k)
                if isinstance(v, (dict, list)):
                    out.extend(walk(v, p))
                else:
                    if any(x in str(k).lower() for x in ("cfg", "config", "env", "api", "gateway", "gw", "host", "port", "base")):
                        out.append((p, v))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                out.extend(walk(v, f"{path}[{i}]"))
        return out

    hits = walk(data)
    print("Found", len(hits), "config-ish leaf keys")
    for p, v in hits[:200]:
        print(p, "=", v)
    if len(hits) > 200:
        print("...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
