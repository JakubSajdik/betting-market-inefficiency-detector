import base64
import datetime as dt
from typing import Any, Iterable, Tuple

import blackboxprotobuf
import requests


def wcf_date_str(d: dt.datetime, offset: str = "+0100") -> str:
    return f"/Date({int(d.timestamp() * 1000)}{offset})/"


def b2s(b: bytes) -> str:
    # Make output safe for Windows consoles with legacy encodings.
    s = b.decode("utf-8", errors="replace")
    return s.encode("ascii", errors="backslashreplace").decode("ascii")


def walk(x: Any, path: list[Any] | None = None) -> Iterable[Tuple[list[Any], Any]]:
    if path is None:
        path = []
    yield path, x
    if isinstance(x, dict):
        for k, v in x.items():
            yield from walk(v, path + [k])
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk(v, path + [i])


def main() -> int:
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
    to = now + dt.timedelta(days=3)
    resp = s.post(
        "https://sport.synottip.sk/WebServices/Api/SportsBettingService.svc/GetWebStandardEvents",
        json={
            "LanguageID": 17,
            "Token": token,
            "CategoryID": 28,
            "From": wcf_date_str(now, "+0100"),
            "To": wcf_date_str(to, "+0100"),
            "Top": 30,
            "Skip": 0,
            "IncludeLiveCategories": False,
        },
        timeout=60,
    ).json()

    decoded, _typedef = blackboxprotobuf.decode_message(base64.b64decode(resp["ReturnValue"]))

    # Find dict nodes that contain a likely odds integer and some nearby bytes labels.
    hits = []
    for path, node in walk(decoded):
        if not isinstance(node, dict):
            continue
        ints = [(k, v) for k, v in node.items() if isinstance(v, int) and 1010 <= v <= 10000]
        if not ints:
            continue
        labels = []
        for k, v in node.items():
            if isinstance(v, bytes):
                s2 = b2s(v)
                if 0 < len(s2) <= 60:
                    labels.append((k, s2))
        if labels:
            hits.append((path, ints, labels))

    print("hit_nodes", len(hits))
    for path, ints, labels in hits[:30]:
        print("--- path", path)
        print(" ints", ints[:6])
        print(" labels", labels[:6])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

