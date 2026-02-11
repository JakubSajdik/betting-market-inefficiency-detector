import base64
import datetime as dt
from typing import Any, Iterable

import blackboxprotobuf
import requests


def wcf_date_str(d: dt.datetime, offset: str = "+0100") -> str:
    return f"/Date({int(d.timestamp() * 1000)}{offset})/"


def b2s(b: bytes) -> str:
    return b.decode("utf-8", errors="replace")


def walk_with_parents(x: Any, parents: list[Any] | None = None) -> Iterable[tuple[list[Any], Any]]:
    if parents is None:
        parents = []
    yield parents, x
    if isinstance(x, dict):
        for k, v in x.items():
            yield from walk_with_parents(v, parents + [k])
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from walk_with_parents(v, parents + [i])


def pick_first_event(decoded: dict[str, Any]) -> dict[str, Any] | None:
    # Heuristic: find a dict that contains a match name with " - ".
    for path, v in walk_with_parents(decoded):
        if isinstance(v, bytes):
            s = b2s(v)
            if " - " in s and 5 < len(s) < 120:
                # Return the nearest dict ancestor that looks like an "event".
                for i in range(len(path) - 1, -1, -1):
                    # climb up to find dict container
                    pass
    return None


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
            "CategoryID": 28,  # Futbal
            "GameIds": None,
            "From": wcf_date_str(now, "+0100"),
            "To": wcf_date_str(to, "+0100"),
            "OddsFrom": None,
            "OddsTo": None,
            "SearchTerm": None,
            "Top": 5,
            "Skip": 0,
            "IncludeLiveCategories": False,
        },
        timeout=60,
    ).json()

    decoded, typedef = blackboxprotobuf.decode_message(base64.b64decode(resp["ReturnValue"]))

    # Print some quick metrics to orient ourselves.
    print("decoded_top_keys:", list(decoded.keys()))
    print("typedef_top_keys:", list(typedef.keys()))

    # Find first match name string.
    match_name = None
    match_path = None
    for path, v in walk_with_parents(decoded):
        if isinstance(v, bytes):
            s2 = b2s(v)
            if " - " in s2 and 5 < len(s2) < 140:
                match_name = s2
                match_path = path
                break

    print("first_match:", match_name)
    print("match_path:", match_path)

    # Collect nearby numeric values (potentially odds encoded as ints).
    if match_path:
        # Take a slice around the match string by dumping the nearest dict ancestor.
        # Climb up to dict container.
        container = decoded
        stack = []
        for p in match_path[:-1]:
            stack.append((container, p))
            container = container[p]

        # climb until dict
        while stack and not isinstance(container, dict):
            container, _p = stack.pop()
        if isinstance(container, dict):
            # Print keys and small summary of value types.
            summary = {}
            for k, v in container.items():
                if isinstance(v, bytes):
                    summary[k] = f"bytes:{b2s(v)[:60]}"
                elif isinstance(v, (int, float, str, bool)) or v is None:
                    summary[k] = f"{type(v).__name__}:{v}"
                elif isinstance(v, list):
                    summary[k] = f"list(len={len(v)})"
                elif isinstance(v, dict):
                    summary[k] = f"dict(keys={list(v.keys())[:10]})"
                else:
                    summary[k] = type(v).__name__
            print("nearest_dict_summary:", summary)

            nums = []
            for _path, v in walk_with_parents(container):
                if isinstance(v, (int, float)) and 100 <= v <= 100000:
                    nums.append((v, _path))
            nums = nums[:50]
            print("nearby_numeric_candidates(count=%d):" % len(nums))
            for v, p in nums:
                print(" ", v, p)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

