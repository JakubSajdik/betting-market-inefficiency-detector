import json
import sys

from curl_cffi import requests


def uprint(s: str) -> None:
    sys.stdout.buffer.write(s.encode("utf-8", errors="replace") + b"\n")


def main() -> int:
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
    s.post(
        "https://www.chance.sk/rest/common/v1/init-web",
        json={"parameters": [], "restartSession": False, "consents": []},
        timeout=30,
    ).raise_for_status()

    tree = s.get("https://www.chance.sk/rest/offer/v6/sports", timeout=30).json().get("data")

    def find_supersport(node, supersport_id: int):
        if isinstance(node, dict) and node.get("type") == "SUPERSPORT" and node.get("id") == supersport_id:
            return node
        for ch in (node.get("children") or []) if isinstance(node, dict) else []:
            got = find_supersport(ch, supersport_id)
            if got:
                return got
        return None

    futbal = find_supersport(tree, 16)
    if not futbal:
        uprint("Futbal supersport not found")
        return 2

    uprint("Futbal node:")
    uprint(json.dumps({k: futbal.get(k) for k in ("id", "type", "title", "url", "count")}, ensure_ascii=False, indent=2))
    comps = []

    def walk(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "COMPETITION":
            comps.append(
                {
                    "id": node.get("id"),
                    "title": node.get("title"),
                    "count": node.get("count"),
                    "url": node.get("url"),
                    "competitionAnnualId": node.get("competitionAnnualId"),
                    "groupId": node.get("groupId"),
                    "superSportId": node.get("superSportId"),
                }
            )
        for ch in node.get("children") or []:
            walk(ch)

    walk(futbal)

    uprint(f"competitions_under_futbal: {len(comps)}")
    uprint(json.dumps(comps[:40], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
