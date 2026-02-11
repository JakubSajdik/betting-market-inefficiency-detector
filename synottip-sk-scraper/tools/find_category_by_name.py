import base64
import datetime as dt
from typing import Any

import blackboxprotobuf
import requests


def wcf_date_str(d: dt.datetime, offset: str = "+0100") -> str:
    return f"/Date({int(d.timestamp() * 1000)}{offset})/"


def b2s(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def walk(x: Any):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from walk(v)


def main() -> int:
    term = "Futbal"

    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": "https://sport.synottip.sk",
            "Referer": "https://sport.synottip.sk/",
        }
    )
    s.get("https://sport.synottip.sk/", timeout=30)
    token = s.post(
        "https://sport.synottip.sk/WebServices/ApiSession/SportsBettingSessionService.svc/GetLiveInitData",
        json={
            "Version": "CZ-I",
            "LanguageID": 17,
            "AppType": 1,
            "CanGetRightBanner": True,
            "RecaptchaResponse": None,
        },
        timeout=30,
    ).json()["Token"]

    now = dt.datetime.now()
    to = now + dt.timedelta(days=7)
    resp = s.post(
        "https://sport.synottip.sk/WebServices/Api/SportsBettingService.svc/GetWebStandardCategories",
        json={
            "LanguageID": 17,
            "Token": token,
            "ParentCategoryID": 0,
            "From": wcf_date_str(now, "+0100"),
            "To": wcf_date_str(to, "+0100"),
            "TimeStamp": 0,
            "IncludeLiveCategories": True,
        },
        timeout=30,
    ).json()

    msg, _typedef = blackboxprotobuf.decode_message(base64.b64decode(resp["ReturnValue"]))

    matches = []
    for node in walk(msg):
        # Heuristic: category nodes we've seen are nested dicts with keys "1","2","3" inside.
        if "1" in node and "2" in node:
            v1, v2 = node.get("1"), node.get("2")
            if isinstance(v1, bytes) and isinstance(v2, bytes):
                name = b2s(v2)
                if term.lower() in name.lower():
                    matches.append((b2s(v1), name))
        # Another common nesting: {"1": {"1": id, "2": name, ...}}
        inner = node.get("1") if isinstance(node, dict) else None
        if isinstance(inner, dict) and isinstance(inner.get("1"), bytes) and isinstance(inner.get("2"), bytes):
            cid = b2s(inner["1"])
            name = b2s(inner["2"])
            if term.lower() in name.lower():
                matches.append((cid, name))

    # Unique + print.
    seen = set()
    out = []
    for cid, name in matches:
        k = (cid, name)
        if k in seen:
            continue
        seen.add(k)
        out.append(k)

    print("matches", len(out))
    for cid, name in out[:50]:
        print(cid, "=>", name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

