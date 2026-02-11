"""
Normalization + storage layer for multiple bookmaker scrapers.

This package is intentionally thin: it calls the existing scrapers/extractors
as-is (via small adapters) and maps their raw output into a canonical schema,
then stores both raw + normalized snapshots to SQLite.
"""

