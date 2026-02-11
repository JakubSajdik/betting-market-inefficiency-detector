# chance.sk unofficial API (football prematch)

Small local HTTP API that exposes a stable odds schema for `chance.sk` football prematch.

## Install

```powershell
python -m pip install -r requirements.txt
```

## Run

```powershell
python -m uvicorn chance_sk_unofficial.server:app --host 127.0.0.1 --port 8000
```

## Endpoints

- `GET /health`
- `GET /events?sport=football&days_ahead=3&max_matches=60&page_size=80`
- `GET /odds/prematch?sport=football&days_ahead=3&max_matches=30&page_size=60`

Notes:
- Upstream is protected by anti-bot; the client uses `curl_cffi` browser impersonation and always boots a fresh session via `/rest/common/v1/init-web`.
- `max_matches` controls how many matches we fetch details for (each match requires one upstream call).
