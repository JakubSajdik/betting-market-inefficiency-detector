import json
import sys

from curl_cffi import requests


def main() -> int:
    def uprint(s: str) -> None:
        sys.stdout.buffer.write(s.encode("utf-8", errors="replace") + b"\n")

    s = requests.Session()
    s.impersonate = "chrome120"
    s.headers.update(
        {
            "Accept": "application/json",
            "Accept-Language": "sk-SK,sk;q=0.9,en;q=0.8",
            "Referer": "https://www.chance.sk/",
            "Origin": "https://www.chance.sk",
        }
    )

    init = s.post(
        "https://www.chance.sk/rest/common/v1/init-web",
        json={"parameters": [], "restartSession": False, "consents": []},
        timeout=30,
    )
    init.raise_for_status()

    r = s.get("https://www.chance.sk/rest/offer/v6/sports", timeout=30)
    r.raise_for_status()
    data = r.json()

    uprint("type: " + type(data).__name__)
    if isinstance(data, dict):
        uprint("keys: " + repr(sorted(list(data.keys()))[:50]))

    root = data.get("data", data)
    uprint("root keys: " + repr(list(root.keys()) if isinstance(root, dict) else type(root).__name__))
    if isinstance(root, dict):
        ch = root.get("children") or []
        uprint("root children: " + str(len(ch)))
        if ch:
            import itertools

            sample = list(itertools.islice(ch, 3))
            uprint("sample child[0..2]:")
            uprint(json.dumps(sample, ensure_ascii=False, indent=2)[:1500])

    def walk(node, out):
        if not isinstance(node, dict):
            return
        ntype = node.get("type")
        if ntype and any(x in str(ntype).lower() for x in ("sport", "sports")):
            out.append(
                {
                    "id": node.get("id"),
                    "type": node.get("type"),
                    "title": node.get("title") or node.get("name"),
                    "code": node.get("code") or node.get("sportCode"),
                }
            )
        for ch in node.get("children") or []:
            walk(ch, out)

    sports = []
    walk(root, sports)

    uprint("sports_found: " + str(len(sports)))
    # Try to locate football.
    football = [s for s in sports if (s.get("title") or "").lower() in ("futbal", "football", "soccer")]
    uprint("football_matches: " + str(len(football)))
    if football:
        uprint(json.dumps(football, ensure_ascii=False, indent=2))
    else:
        uprint(json.dumps(sports[:200], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
