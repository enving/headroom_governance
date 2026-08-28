"""Session-scoped anonymization mapping store.

Each request_id maps to the {original_value: placeholder_token} dict
built during INPUT_RECEIVED. The mapping is popped at RESPONSE_RECEIVED
so that in-place de-anonymization of the response body works correctly.
"""
from __future__ import annotations

import threading
import time

_DEFAULT_TTL = 1800  # 30 min — matches CCR default


class _Entry:
    __slots__ = ("mapping", "expires_at")

    def __init__(self, mapping: dict[str, str], ttl: float) -> None:
        self.mapping = mapping
        self.expires_at = time.monotonic() + ttl


class AnonymizationStore:
    def __init__(self, ttl: float = _DEFAULT_TTL) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, _Entry] = {}
        self._ttl = ttl

    def put(self, request_id: str, mapping: dict[str, str]) -> None:
        with self._lock:
            self._data[request_id] = _Entry(mapping, self._ttl)
            self._evict_locked()

    def pop(self, request_id: str) -> dict[str, str]:
        with self._lock:
            entry = self._data.pop(request_id, None)
            return entry.mapping if entry else {}

    def _evict_locked(self) -> None:
        now = time.monotonic()
        expired = [k for k, v in self._data.items() if v.expires_at < now]
        for k in expired:
            del self._data[k]

    # Expose for tests
    def _evict(self) -> None:
        with self._lock:
            self._evict_locked()


_global_store = AnonymizationStore()


def get_anonymization_store() -> AnonymizationStore:
    return _global_store
