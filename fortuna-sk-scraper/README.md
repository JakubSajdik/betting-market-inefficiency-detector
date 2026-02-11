# Fortuna Prematch Scraper

Python scraper for Fortuna Slovakia prematch odds across football, hockey, basketball, and tennis. Includes Playwright discovery, HTTP polling, SQLite storage, JSONL export, and structured logging.

## Setup

1) Create and activate a virtual environment.
2) Install dependencies:

```
pip install -r requirements.txt
python -m playwright install
```

## Usage

Local API mode (serves odds to your bot over HTTP):

```bash
pip install -r requirements.txt
python -m fortuna_scraper.api --host 127.0.0.1 --port 8000
```

Then fetch prematch odds (example):

```bash
curl "http://127.0.0.1:8000/odds/prematch?sports=football&cache_ttl_seconds=3"
```

Discovery mode (identifies candidate JSON endpoints):

```
python main.py --mode discovery --sports football,hockey,basketball,tennis --headless true
```

Production mode (polls every 2 minutes). The scraper first tries HTTP endpoints,
then captures websocket payloads via Playwright, and finally falls back to page
state extraction if needed:

```
python main.py --sports football,hockey,basketball,tennis --interval 120 --headless true --db data/fortuna_odds.sqlite --export-jsonl data/odds.jsonl
```

## CLI Flags

- `--sports`: Comma-separated sports list.
- `--interval`: Poll interval in seconds.
- `--headless`: `true` or `false`.
- `--db`: SQLite file path.
- `--export-jsonl`: Optional JSONL path for debugging.
- `--mode`: `production` or `discovery`.
- `--discovery-output`: Directory for discovery reports.

## Data Schema

Each stored record uses:

- `bookmaker`: `fortuna.sk`
- `sport`
- `league`
- `event_name`
- `start_time_utc`
- `home_team`, `away_team`
- `market`
- `selection`
- `odds_decimal`
- `source_url`
- `event_id`
- `market_key`
- `scraped_at_utc`

## Extending Sports/Markets

Central configuration lives in `fortuna_scraper/config.py`:

- `SPORT_URLS`: prematch page URLs per sport.
- `ENDPOINT_HINTS`: populate with stable JSON endpoints found in discovery reports.
- `MARKET_ALIASES` and `SELECTION_ALIASES`: normalization rules.

Parsing logic is in `fortuna_scraper/parsers.py`. Add new parsers if the JSON schema changes.

## Troubleshooting

- If discovery reports no endpoints, check that `SPORT_URLS` are correct.
- If you see `schema_changed_*` logs, update the parser to match the new JSON shape.
- For Playwright issues on Windows, re-run `python -m playwright install`.
