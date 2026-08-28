"""AnonymizerExtension — PipelineExtension that anonymizes PII before the LLM
sees a request and restores originals in the response.

Activate:
    HEADROOM_ANON=1 headroom proxy --port 8787

Or pass directly:
    from headroom.anonymizer import AnonymizerExtension, AnonymizerConfig
    ext = AnonymizerExtension(AnonymizerConfig(enabled=True))
    # then pass ext to HeadroomProxy(config=ProxyConfig(pipeline_extensions=[ext]))
"""
from __future__ import annotations

import collections
import logging
import re
import threading
from typing import Any

from ..pipeline import PipelineEvent, PipelineStage
from ._audit import get_audit_log
from ._config import AnonymizerConfig
from ._engine import anonymize_messages, deanonymize_response
from ._store import get_anonymization_store

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Global dashboard counters
# ---------------------------------------------------------------------------

_stats_lock = threading.Lock()
_stats: dict[str, Any] = {
    "requests_anonymized": 0,
    "requests_cleared": 0,
    "total_entities_replaced": 0,
    "entity_type_counts": {},
}

# ---------------------------------------------------------------------------
# Runtime config overrides (updated via /admin/anon/config API)
# ---------------------------------------------------------------------------

_runtime_config_lock = threading.Lock()
_runtime_config_overrides: dict[str, Any] = {}


def update_runtime_config(overrides: dict[str, Any]) -> None:
    """Update anonymizer config at runtime without restart."""
    with _runtime_config_lock:
        _runtime_config_overrides.update(overrides)


def get_runtime_config() -> dict[str, Any]:
    with _runtime_config_lock:
        return dict(_runtime_config_overrides)


# ---------------------------------------------------------------------------
# Module-level handle to the active extension (for streaming path)
# ---------------------------------------------------------------------------

_active_extension: "AnonymizerExtension | None" = None  # set in __init__


def get_active_extension() -> "AnonymizerExtension | None":
    return _active_extension

_TOKEN_TYPE_RE = re.compile(r"§([A-Z_]+)_\d+§")


def get_anonymizer_stats() -> dict[str, Any]:
    with _stats_lock:
        return {
            "requests_anonymized": _stats["requests_anonymized"],
            "requests_cleared": _stats["requests_cleared"],
            "total_entities_replaced": _stats["total_entities_replaced"],
            "entity_type_counts": dict(_stats["entity_type_counts"]),
        }


def reset_anonymizer_stats() -> None:
    with _stats_lock:
        _stats["requests_anonymized"] = 0
        _stats["requests_cleared"] = 0
        _stats["total_entities_replaced"] = 0
        _stats["entity_type_counts"] = {}


def _extract_entity_types(mapping: dict[str, str]) -> list[str]:
    types = []
    for token in mapping.values():
        m = _TOKEN_TYPE_RE.match(token)
        if m:
            types.append(m.group(1))
    return types


# ---------------------------------------------------------------------------
# Extension
# ---------------------------------------------------------------------------


class AnonymizerExtension:
    """Headroom PipelineExtension: anonymize → LLM → de-anonymize."""

    def __init__(self, config: AnonymizerConfig | None = None) -> None:
        self.config = config or AnonymizerConfig.from_env()
        self._store = get_anonymization_store()
        self._audit = get_audit_log(self.config.audit_log)
        self._ner_fn = self._build_ner_fn()
        # Register as the process-wide active extension for the streaming path
        global _active_extension
        _active_extension = self

    def _effective_config(self) -> AnonymizerConfig:
        """Merge base config with any runtime overrides set via the API."""
        import copy

        overrides = get_runtime_config()
        if not overrides:
            return self.config
        cfg = copy.copy(self.config)
        for k, v in overrides.items():
            if hasattr(cfg, k):
                object.__setattr__(cfg, k, v)
        return cfg

    def get_streaming_deanonymizer(self, request_id: str) -> "StreamingDeanonymizer | None":
        """Return a StreamingDeanonymizer for the given request, or None."""
        from ._streaming import StreamingDeanonymizer

        mapping = self._store.pop(request_id)
        if not mapping:
            return None
        reverse = {v: k for k, v in mapping.items()}
        return StreamingDeanonymizer(reverse)

    def _build_ner_fn(self):
        backend = self.config.ner_backend
        if backend == "spacy":
            from ._ner import spacy_ner_spans

            model = self.config.spacy_model
            return lambda text: spacy_ner_spans(text, model)
        if backend == "ollama":
            from ._ner import ollama_ner_spans

            model = self.config.ollama_model
            url = self.config.ollama_url
            sys_prompt = self.config.ollama_system_prompt
            return lambda text: ollama_ner_spans(text, model, url, sys_prompt)
        return None

    # PipelineExtension protocol
    def on_pipeline_event(self, event: PipelineEvent) -> PipelineEvent | None:
        if not self.config.enabled:
            return event

        if event.stage == PipelineStage.INPUT_RECEIVED and event.messages is not None:
            return self._handle_input(event)

        if event.stage == PipelineStage.RESPONSE_RECEIVED and event.response is not None:
            self._handle_response(event)

        return event

    # ------------------------------------------------------------------

    def _handle_input(self, event: PipelineEvent) -> PipelineEvent:
        mapping: dict[str, str] = {}
        try:
            new_messages = anonymize_messages(
                event.messages,
                mapping,
                self.config,
                self._ner_fn if self.config.ner_backend != "none" else None,
            )
        except Exception as exc:
            logger.warning("anonymizer: input processing failed, passing through: %s", exc)
            self._store.put(event.request_id, {})
            return event

        self._store.put(event.request_id, mapping)

        entity_count = len(mapping)
        entity_types = _extract_entity_types(mapping)

        with _stats_lock:
            if entity_count > 0:
                _stats["requests_anonymized"] += 1
                _stats["total_entities_replaced"] += entity_count
                for t in entity_types:
                    _stats["entity_type_counts"][t] = (
                        _stats["entity_type_counts"].get(t, 0) + 1
                    )
            else:
                _stats["requests_cleared"] += 1

        if self._audit and entity_count > 0:
            self._audit.record(
                request_id=event.request_id,
                entities_found=entity_count,
                entity_types=list(set(entity_types)),
                provider=event.provider,
                model=event.model,
            )

        if entity_count > 0:
            type_summary = ", ".join(
                f"{k}={v}"
                for k, v in collections.Counter(entity_types).most_common(5)
            )
            logger.info(
                "anonymizer [%s]: replaced %d entities (%s)",
                event.request_id[:8],
                entity_count,
                type_summary,
            )

        event.messages = new_messages
        return event

    def _handle_response(self, event: PipelineEvent) -> None:
        mapping = self._store.pop(event.request_id)
        if not mapping:
            return
        try:
            deanonymize_response(event.response, mapping)
        except Exception as exc:
            logger.warning("anonymizer: response de-anonymization failed: %s", exc)
