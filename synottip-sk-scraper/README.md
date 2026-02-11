# synottip-sk-scraper (unofficial API)

Unofficial local HTTP API for `https://sport.synottip.sk` focused on **football prematch 1X2 odds**.

## What it does

- Discovers/uses Synottip upstream WCF JSON endpoints:
  - Session token bootstrap: `WebServices/ApiSession/SportsBettingSessionService.svc/GetLiveInitData`
  - Prematch offer feed (protobuf-in-base64): `WebServices/Api/SportsBettingService.svc/GetWebStandardEvents`
- Decodes the `ReturnValue` protobuf payload with `blackboxprotobuf` and extracts:
  - fixtures (event id, name, start time, league)
  - main market odds: `Zapas` (`1`, `X`, `2`)
- Exposes a stable local API via FastAPI.

## Install

```powershell
python -m pip install -r requirements.txt
```

## Run

```powershell
python run_api.py
```

Then open:

- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/odds/prematch?sport=football`

## Notes

- The upstream requires a session `Token`; without it responses return `{"Result":0,...}` (Failed).
- Response payloads are base64-encoded protobuf; this project decodes them without official `.proto` files.
- A tiny TTL cache (3s) is enabled by default to avoid hammering the bookmaker.

