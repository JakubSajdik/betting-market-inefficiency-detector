"""
arb/

Offline arbitrage detection layer on top of the existing SQLite schema produced by `pipeline/`.

Hard rules:
- No HTTP calls (offline only).
- Do not modify `pipeline/` or any extractor packages.
"""

from __future__ import annotations

__all__ = [
    "__version__",
]

__version__ = "0.1.0"

