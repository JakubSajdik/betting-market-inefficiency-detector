This folder contains the SQLite DBs used by the pipeline and the monitoring dashboard.

- `odds.db`: full DB produced by the frozen pipeline (your local runs)
- `demo_odds.db`: small sample DB used for demo/review (no scrapers needed)

To (re)build the demo DB from a full DB:

```bash
python scripts/build_demo_db.py --in data/odds.db --out data/demo_odds.db --max-snapshots 15000
```

