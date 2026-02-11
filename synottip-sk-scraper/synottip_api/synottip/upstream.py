from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import blackboxprotobuf

from synottip_api.http_client import HttpClient, UpstreamError
from synottip_api.models import OddsRecord, utc_now_iso
from synottip_api.synottip.utils import bytes_to_str, fixed32_to_float, ms_to_utc_iso, wcf_date_str


SPORT_SYNOTTIP_BASE = "https://sport.synottip.sk"
SESSION_SVC = f"{SPORT_SYNOTTIP_BASE}/WebServices/ApiSession/SportsBettingSessionService.svc"
ODDS_SVC = f"{SPORT_SYNOTTIP_BASE}/WebServices/Api/SportsBettingService.svc"


FOOTBALL_CATEGORY_ID = 28  # "Futbal" (discovered via decoded categories response)


@dataclass
class TokenState:
    token: str
    obtained_at_utc: datetime


class SynottipUpstream:
    def __init__(self, http: Optional[HttpClient] = None) -> None:
        self.http = http or HttpClient()
        self._token_state: Optional[TokenState] = None

        # Warm up cookies (ASP.NET session) - required for token bootstrap.
        try:
            self.http.get(SPORT_SYNOTTIP_BASE)
        except Exception:
            # Non-fatal; retries will happen on real calls.
            pass

    def _get_token(self) -> str:
        # Token seems stable for a while; refresh periodically.
        if self._token_state and (datetime.now(timezone.utc) - self._token_state.obtained_at_utc) < timedelta(minutes=10):
            return self._token_state.token

        data = self.http.post_json(
            f"{SESSION_SVC}/GetLiveInitData",
            {
                "Version": "CZ-I",
                "LanguageID": 17,
                "AppType": 1,  # PartialPrematch
                "CanGetRightBanner": True,
                "RecaptchaResponse": None,
            },
        )
        if data.get("Result") != 1 or not data.get("Token"):
            raise UpstreamError(f"Token bootstrap failed: {data!r}")

        token = str(data["Token"])
        self._token_state = TokenState(token=token, obtained_at_utc=datetime.now(timezone.utc))
        return token

    def fetch_web_standard_events_raw(
        self,
        *,
        category_id: int,
        from_dt: datetime,
        to_dt: datetime,
        top: int = 200,
        skip: int = 0,
    ) -> dict[str, Any]:
        token = self._get_token()
        payload: dict[str, Any] = {
            "LanguageID": 17,
            "Token": token,
            "CategoryID": category_id,
            "GameIds": None,
            "From": wcf_date_str(from_dt),
            "To": wcf_date_str(to_dt),
            "OddsFrom": None,
            "OddsTo": None,
            "SearchTerm": None,
            "Top": top,
            "Skip": skip,
            "IncludeLiveCategories": False,
        }
        data = self.http.post_json(f"{ODDS_SVC}/GetWebStandardEvents", payload)
        # Result enum: 0 Failed, 1 Success, 2 NoChange, 3 SessionExpired
        if data.get("Result") == 3:
            # Token expired; refresh once.
            self._token_state = None
            token = self._get_token()
            payload["Token"] = token
            data = self.http.post_json(f"{ODDS_SVC}/GetWebStandardEvents", payload)

        if data.get("Result") != 1:
            raise UpstreamError(f"GetWebStandardEvents failed: {data!r}")
        if not data.get("ReturnValue"):
            raise UpstreamError("GetWebStandardEvents returned empty ReturnValue")
        return data

    def _decode_return_value(self, return_value_b64: str) -> dict[str, Any]:
        raw = base64.b64decode(return_value_b64)
        decoded, _typedef = blackboxprotobuf.decode_message(raw)
        return decoded

    @staticmethod
    def _as_dict(v: Any) -> dict[str, Any]:
        # blackboxprotobuf may infer "repeated" and return lists for some fields.
        if isinstance(v, list):
            v = v[0] if v else {}
        return v if isinstance(v, dict) else {}

    def fetch_prematch_football_odds(self, *, scraped_at_utc: Optional[str] = None) -> list[OddsRecord]:
        scraped_at = scraped_at_utc or utc_now_iso()
        now = datetime.now(timezone.utc).astimezone()  # local tz for wcf_date_str()
        to = now + timedelta(days=7)

        raw = self.fetch_web_standard_events_raw(
            category_id=FOOTBALL_CATEGORY_ID,
            from_dt=now,
            to_dt=to,
            top=250,
            skip=0,
        )
        decoded = self._decode_return_value(raw["ReturnValue"])

        # Observed structure (blackboxprotobuf decoded):
        # decoded["1"]["1"]["4"]["2"] -> list of "competition" nodes
        # competition["1"]["2"] -> league name (bytes)
        # competition["1"]["5"] -> list of matches (dicts)
        lvl1 = self._as_dict(decoded.get("1"))
        lvl2 = self._as_dict(lvl1.get("1"))
        lvl3 = self._as_dict(lvl2.get("4"))
        comps = lvl3.get("2", [])

        out: list[OddsRecord] = []
        source_url = f"{ODDS_SVC}/GetWebStandardEvents"

        for comp in comps if isinstance(comps, list) else []:
            comp_node = comp.get("1") if isinstance(comp, dict) else None
            if not isinstance(comp_node, dict):
                continue

            league_name = bytes_to_str(comp_node.get("2"))
            matches = comp_node.get("5", [])
            if not isinstance(matches, list):
                continue

            for match in matches:
                if not isinstance(match, dict):
                    continue

                event_id = bytes_to_str(match.get("5"))
                event_name = bytes_to_str(match.get("2"))
                start_ms = None
                if isinstance(match.get("4"), dict):
                    start_ms = match["4"].get("1")

                if not event_id or not event_name or not isinstance(start_ms, int):
                    continue

                start_time_utc = ms_to_utc_iso(start_ms)

                # Minimal "main odds" extraction:
                # match["6"]["3"] -> market dict (often "Zapas" 1X2)
                group = match.get("6")
                if not isinstance(group, dict):
                    continue
                market = group.get("3")
                if not isinstance(market, dict):
                    continue

                market_name = bytes_to_str(market.get("2")) or "Match"
                selections = (market.get("6") or {}).get("4") if isinstance(market.get("6"), dict) else None
                if not isinstance(selections, list):
                    continue

                for sel in selections:
                    if not isinstance(sel, dict):
                        continue
                    sel_name = bytes_to_str(sel.get("2"))
                    odd = fixed32_to_float(sel.get("3"))
                    if not sel_name or odd is None:
                        continue

                    # Synottip uses "0" for draw in the 1X2 market.
                    selection_name = {"0": "X"}.get(sel_name, sel_name)

                    out.append(
                        OddsRecord.build(
                            event_id=event_id,
                            event_name=event_name,
                            start_time_utc=start_time_utc,
                            league_name=league_name,
                            market_name=market_name,
                            selection_name=selection_name,
                            odds_decimal=round(float(odd), 3),
                            scraped_at_utc=scraped_at,
                            source_url=source_url,
                            raw={
                                "synottip": {
                                    "event_internal_id": match.get("1"),
                                    "selection_id": bytes_to_str(sel.get("1")),
                                    "group_name": bytes_to_str(group.get("2")),
                                    "market_id": bytes_to_str(market.get("1")),
                                }
                            },
                        )
                    )

        return out

