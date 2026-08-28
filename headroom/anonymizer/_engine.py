"""Core anonymization and de-anonymization engine.

Design:
- anonymize_text()     — scan one string, replace PII with §TYPE_NNN§ tokens
- anonymize_messages() — walk the full Anthropic messages array recursively
- deanonymize_*()      — reverse substitution (used on response body in-place)

The `mapping` dict (original → token) is shared across all messages in a
single request so the same IBAN always maps to the same §IBAN_001§ token,
making the anonymized context coherent for the LLM.
"""
from __future__ import annotations

import re
from typing import Any

from ._config import AnonymizerConfig
from ._patterns import PATTERN_REGISTRY


def _make_token(fmt: str, entity_type: str, n: int) -> str:
    return fmt.format(type=entity_type, n=n)


def anonymize_text(
    text: str,
    mapping: dict[str, str],
    counters: dict[str, int],
    config: AnonymizerConfig,
    ner_spans: list[tuple[int, int, str]] | None = None,
) -> str:
    """Replace PII in *text* with placeholder tokens.

    *mapping* and *counters* are mutated in-place so the caller can accumulate
    state across multiple calls within the same request.
    """
    if not text:
        return text

    replacements: list[tuple[int, int, str]] = []  # (start, end, token)

    # --- Regex patterns ---
    active: list[tuple[re.Pattern, str]] = []
    for name in config.patterns:
        if name in PATTERN_REGISTRY:
            active.append(PATTERN_REGISTRY[name])
    for custom in config.custom_patterns:
        try:
            pat = re.compile(custom["pattern"])
            label = str(custom.get("name", "CUSTOM")).upper()
            active.append((pat, label))
        except re.error:
            pass

    for pat, label in active:
        for m in pat.finditer(text):
            original = m.group()
            if original not in mapping:
                counters[label] = counters.get(label, 0) + 1
                mapping[original] = _make_token(config.placeholder_format, label, counters[label])
            replacements.append((m.start(), m.end(), mapping[original]))

    # --- NER spans ---
    if ner_spans:
        for start, end, label in ner_spans:
            original = text[start:end]
            if not original.strip():
                continue
            if original not in mapping:
                counters[label] = counters.get(label, 0) + 1
                mapping[original] = _make_token(config.placeholder_format, label, counters[label])
            replacements.append((start, end, mapping[original]))

    if not replacements:
        return text

    # Sort by position; drop overlapping spans (first wins)
    replacements.sort(key=lambda x: x[0])
    merged: list[tuple[int, int, str]] = []
    last_end = -1
    for start, end, token in replacements:
        if start >= last_end:
            merged.append((start, end, token))
            last_end = end

    parts: list[str] = []
    prev = 0
    for start, end, token in merged:
        parts.append(text[prev:start])
        parts.append(token)
        prev = end
    parts.append(text[prev:])
    return "".join(parts)


def _anonymize_content(
    content: Any,
    mapping: dict[str, str],
    counters: dict[str, int],
    config: AnonymizerConfig,
    ner_fn: Any,
) -> Any:
    if isinstance(content, str):
        spans = ner_fn(content) if ner_fn else None
        return anonymize_text(content, mapping, counters, config, spans)
    if isinstance(content, list):
        return [_anonymize_content(item, mapping, counters, config, ner_fn) for item in content]
    if isinstance(content, dict):
        return {k: _anonymize_content(v, mapping, counters, config, ner_fn) for k, v in content.items()}
    return content


def anonymize_messages(
    messages: list[dict[str, Any]],
    mapping: dict[str, str],
    config: AnonymizerConfig,
    ner_fn: Any = None,
) -> list[dict[str, Any]]:
    """Return a new messages list with PII replaced.

    The original list is *not* mutated. *mapping* is updated in-place.
    """
    counters: dict[str, int] = {}
    result = []
    for msg in messages:
        new_msg = dict(msg)
        if "content" in new_msg:
            new_msg["content"] = _anonymize_content(
                new_msg["content"], mapping, counters, config, ner_fn
            )
        result.append(new_msg)
    return result


# ---------------------------------------------------------------------------
# De-anonymization (response side)
# ---------------------------------------------------------------------------


def deanonymize_text(text: str, reverse_mapping: dict[str, str]) -> str:
    if not text or not reverse_mapping:
        return text
    # Longest token first to avoid partial replacement of overlapping tokens
    for token, original in sorted(reverse_mapping.items(), key=lambda x: -len(x[0])):
        text = text.replace(token, original)
    return text


def _deanonymize_value(value: Any, reverse_mapping: dict[str, str]) -> Any:
    if isinstance(value, str):
        return deanonymize_text(value, reverse_mapping)
    if isinstance(value, list):
        return [_deanonymize_value(v, reverse_mapping) for v in value]
    if isinstance(value, dict):
        return {k: _deanonymize_value(v, reverse_mapping) for k, v in value.items()}
    return value


def deanonymize_response(response_body: dict[str, Any], mapping: dict[str, str]) -> None:
    """Mutate *response_body* in-place to restore original values.

    Because headroom passes `backend_response.body` by reference to the
    PipelineEvent, mutations here are visible in the final JSONResponse
    without any changes to the proxy handler.
    """
    if not mapping:
        return
    reverse_mapping = {v: k for k, v in mapping.items()}
    for key in list(response_body.keys()):
        response_body[key] = _deanonymize_value(response_body[key], reverse_mapping)
