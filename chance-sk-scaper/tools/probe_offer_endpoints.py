import json
import sys
from typing import Any

from curl_cffi import requests


def uprint(s: str) -> None:
    sys.stdout.buffer.write(s.encode("utf-8", errors="replace") + b"\n")


def req_json(ses: requests.Session, method: str, url: str, payload: Any | None = None):
    if method == "GET":
        r = ses.get(url, timeout=30)
    elif method == "POST":
        r = ses.post(url, json=payload, timeout=30)
    else:
        raise ValueError(method)
    return r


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

    tests = [
        ("POST", "https://www.chance.sk/rest/offer/v2/matches", {"competitionId": 120, "onlyPrematch": True}),
        ("POST", "https://www.chance.sk/rest/offer/v2/matches", {"competitionAnnualId": 247915, "onlyPrematch": True}),
        ("POST", "https://www.chance.sk/rest/offer/v2/matches", {"superSportId": 16, "onlyPrematch": True}),
        ("POST", "https://www.chance.sk/rest/offer/v2/matches", {"superSportIds": [16], "onlyPrematch": True}),
        ("POST", "https://www.chance.sk/rest/offer/v2/matches", {"ids": [7158577]}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"superSportId": 16}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"superSportIds": [16]}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"competitionId": 120}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"competitionAnnualId": 247915}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"path": "/kurzy/futbal-16"}),
        ("POST", "https://www.chance.sk/rest/offer/v2/offer?limit=3", {"url": "/kurzy/futbal-16"}),
    ]

    for method, url, payload in tests:
        uprint("\n== " + method + " " + url)
        uprint("payload: " + json.dumps(payload, ensure_ascii=False))
        r = req_json(s, method, url, payload)
        uprint("status: " + str(r.status_code))
        ct = r.headers.get("content-type") or ""
        uprint("content-type: " + ct)
        body = r.text
        if "application/json" in ct:
            try:
                j = r.json()
                uprint("json keys: " + (", ".join(list(j.keys())[:30]) if isinstance(j, dict) else type(j).__name__))
                uprint(json.dumps(j, ensure_ascii=False, indent=2)[:1200])
            except Exception:  # noqa: BLE001
                uprint(body[:1200])
        else:
            uprint(body[:300])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
