-- arb layer migration 001: event_map
-- Deterministic cross-book event linking.

CREATE TABLE IF NOT EXISTS event_map (
  global_event_id TEXT NOT NULL,
  book TEXT NOT NULL,
  source_event_id TEXT NOT NULL,
  sport TEXT NOT NULL,
  league TEXT,
  home_norm TEXT NOT NULL,
  away_norm TEXT NOT NULL,
  start_time_utc TEXT NOT NULL,
  confidence REAL NOT NULL,
  created_at_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  PRIMARY KEY (book, source_event_id)
);

CREATE INDEX IF NOT EXISTS idx_event_map_global_event_id ON event_map(global_event_id);
CREATE INDEX IF NOT EXISTS idx_event_map_sport_start_time ON event_map(sport, start_time_utc);

