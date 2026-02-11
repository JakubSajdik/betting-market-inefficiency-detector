import base64
import datetime as dt
import json
from typing import Any

import blackboxprotobuf
import requests


def wcf_date_str(d: dt.datetime, offset: str = "+0100") -> str:
    return f"/Date({int(d.timestamp() * 1000)}{offset})/"


def normalize_for_json(x: Any) -> Any:
    if isinstance(x, bytes):
        # Try UTF-8 first; otherwise base64.
        try:
            s = x.decode("utf-8")
            if all(32 <= ord(ch) <= 126 for ch in s) and len(s) < 500:
                return {"_bytes_utf8": s}
        except Exception:
            pass
        b64 = base64.b64encode(x).decode("ascii")
        return {"_bytes_b64": b64, "_len": len(x)}
    if isinstance(x, dict):
        return {k: normalize_for_json(v) for k, v in x.items()}
    if isinstance(x, list):
        return [normalize_for_json(v) for v in x]
    return x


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

    init = s.post(
        "https://sport.synottip.sk/WebServices/ApiSession/SportsBettingSessionService.svc/GetLiveInitData",
        json={
            "Version": "CZ-I",
            "LanguageID": 17,
            "AppType": 1,
            "CanGetRightBanner": True,
            "RecaptchaResponse": None,
        },
        timeout=30,
    ).json()
    token = init["Token"]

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

    raw = base64.b64decode(resp["ReturnValue"])
    msg, typedef = blackboxprotobuf.decode_message(raw)

    out = {
        "result": resp.get("Result"),
        "token_present": bool(token),
        "return_value_len": len(resp.get("ReturnValue") or ""),
        "decoded_top_level_keys": list(msg.keys()),
        "decoded": normalize_for_json(msg),
        "typedef": typedef,
    }
    print(json.dumps(out, indent=2)[:5000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

