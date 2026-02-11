from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar


T = TypeVar("T")


@dataclass(frozen=True)
class _Entry(Generic[T]):
    value: T
    expires_at: float


class TTLCache(Generic[T]):
    def __init__(self, ttl_seconds: float) -> None:
        self._ttl = float(ttl_seconds)
        self._store: dict[str, _Entry[T]] = {}

    def get(self, key: str) -> T | None:
        ent = self._store.get(key)
        if not ent:
            return None
        if ent.expires_at < time.time():
            self._store.pop(key, None)
            return None
        return ent.value

    def set(self, key: str, value: T) -> None:
        self._store[key] = _Entry(value=value, expires_at=time.time() + self._ttl)

    def get_or_set(self, key: str, factory: Callable[[], T]) -> T:
        cur = self.get(key)
        if cur is not None:
            return cur
        val = factory()
        self.set(key, val)
        return val
