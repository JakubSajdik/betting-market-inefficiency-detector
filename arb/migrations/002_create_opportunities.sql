-- arb layer migration 002: opportunities
-- v1 stores "new" only (no expiring yet).

CREATE TABLE IF NOT EXISTS opportunities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  global_event_id TEXT NOT NULL,
  market TEXT NOT NULL,
  arb_percentage REAL NOT NULL,
  books_used TEXT NOT NULL, -- JSON
  odds_used TEXT NOT NULL,  -- JSON
  stakes TEXT NOT NULL,     -- JSON
  detected_at_utc TEXT NOT NULL,
  snapshot_mode TEXT NOT NULL, -- latest_per_book or since_minutes
  status TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_opportunities_detected_at ON opportunities(detected_at_utc);
CREATE INDEX IF NOT EXISTS idx_opportunities_global_market ON opportunities(global_event_id, market);

