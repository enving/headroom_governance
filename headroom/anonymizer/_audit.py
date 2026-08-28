"""Optional JSONL audit log for anonymization events (GDPR / compliance)."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class AuditLog:
    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        request_id: str,
        entities_found: int,
        entity_types: list[str],
        provider: str,
        model: str,
    ) -> None:
        entry = {
            "ts": time.time(),
            "request_id": request_id,
            "entities_found": entities_found,
            "entity_types": entity_types,
            "provider": provider,
            "model": model,
        }
        with self._lock:
            try:
                with self._path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception as exc:
                logger.warning("anonymizer audit log write failed: %s", exc)


_audit_log: AuditLog | None = None
_audit_log_lock = threading.Lock()


def get_audit_log(path: str) -> AuditLog | None:
    global _audit_log
    if not path:
        return None
    with _audit_log_lock:
        if _audit_log is None:
            _audit_log = AuditLog(path)
    return _audit_log
