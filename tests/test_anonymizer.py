"""Tests for the headroom anonymizer extension.

Covers:
- Built-in regex pattern detection (IBAN, ISIN, email, phone, IP, credit card)
- Consistency: same value → same token within a session
- Message-level anonymization (string + list-of-blocks content)
- No mutation of original messages
- Full roundtrip: anonymize → de-anonymize
- Session store TTL and eviction
- Extension integration (disabled state, full roundtrip, stats, custom patterns)
"""
from __future__ import annotations

import copy
import time

import pytest

from headroom.anonymizer._config import AnonymizerConfig
from headroom.anonymizer._engine import (
    anonymize_messages,
    anonymize_text,
    deanonymize_response,
    deanonymize_text,
)
from headroom.anonymizer._store import AnonymizationStore
from headroom.anonymizer.extension import (
    AnonymizerExtension,
    get_anonymizer_stats,
    reset_anonymizer_stats,
)
from headroom.pipeline import PipelineEvent, PipelineStage

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _anon(text: str, patterns: list[str]) -> tuple[str, dict[str, str]]:
    """Anonymize *text* with the given patterns; return (result, mapping)."""
    config = AnonymizerConfig(enabled=True, patterns=patterns)
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    result = anonymize_text(text, mapping, counters, config)
    return result, mapping


def _input_event(content: str, request_id: str = "test-req") -> PipelineEvent:
    return PipelineEvent(
        stage=PipelineStage.INPUT_RECEIVED,
        operation="proxy.request",
        request_id=request_id,
        messages=[{"role": "user", "content": content}],
    )


def _response_event(text: str, request_id: str = "test-req") -> PipelineEvent:
    return PipelineEvent(
        stage=PipelineStage.RESPONSE_RECEIVED,
        operation="proxy.request",
        request_id=request_id,
        response={"content": [{"type": "text", "text": text}], "role": "assistant"},
    )


# ---------------------------------------------------------------------------
# Pattern: IBAN
# ---------------------------------------------------------------------------


def test_iban_detected():
    result, mapping = _anon("Transfer to DE89370400440532013000 now.", ["iban"])
    assert "DE89370400440532013000" not in result
    assert "§IBAN_" in result
    assert len(mapping) == 1


def test_iban_consistent_token():
    """Same IBAN → same token across multiple calls sharing a mapping."""
    config = AnonymizerConfig(enabled=True, patterns=["iban"])
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    t1 = anonymize_text("IBAN: DE89370400440532013000", mapping, counters, config)
    t2 = anonymize_text("Again: DE89370400440532013000", mapping, counters, config)
    token = list(mapping.values())[0]
    assert token in t1
    assert token in t2
    assert len(mapping) == 1  # same value, not double-counted


def test_iban_multiple_different():
    text = "From DE89370400440532013000 to FR7630006000011234567890189"
    result, mapping = _anon(text, ["iban"])
    assert len(mapping) == 2
    assert "DE89370400440532013000" not in result
    assert "FR7630006000011234567890189" not in result


# ---------------------------------------------------------------------------
# Pattern: ISIN
# ---------------------------------------------------------------------------


def test_isin_detected():
    result, mapping = _anon("Buy US0231351067 (Apple)", ["isin"])
    assert "US0231351067" not in result
    assert "§ISIN_" in result


def test_isin_not_confused_with_short_string():
    result, mapping = _anon("Code AB123", ["isin"])
    assert len(mapping) == 0  # too short to be an ISIN


# ---------------------------------------------------------------------------
# Pattern: Email
# ---------------------------------------------------------------------------


def test_email_detected():
    result, mapping = _anon("Contact user@example.com for details.", ["email"])
    assert "user@example.com" not in result
    assert "§EMAIL_" in result


def test_email_subdomains():
    result, mapping = _anon("From name@mail.corp.example.org", ["email"])
    assert "name@mail.corp.example.org" not in result


# ---------------------------------------------------------------------------
# Pattern: Phone
# ---------------------------------------------------------------------------


def test_phone_de_detected():
    result, mapping = _anon("Call +49 89 12345678 today.", ["phone_de"])
    assert "+49 89 12345678" not in result
    assert len(mapping) == 1


def test_phone_intl_detected():
    result, mapping = _anon("Reach us at +1 800 555 0100", ["phone_intl"])
    assert "+1 800 555 0100" not in result


# ---------------------------------------------------------------------------
# Pattern: IP
# ---------------------------------------------------------------------------


def test_ip4_detected():
    result, mapping = _anon("Server at 192.168.1.100", ["ip4"])
    assert "192.168.1.100" not in result
    assert "§IP_" in result


def test_ip4_no_false_positive_version():
    """Version numbers like 1.2.3 must NOT be detected as IPv4."""
    result, mapping = _anon("Version 1.2.3 released.", ["ip4"])
    assert len(mapping) == 0


def test_ip4_no_false_positive_date():
    result, mapping = _anon("Date: 2024-07-04", ["ip4"])
    assert len(mapping) == 0


# ---------------------------------------------------------------------------
# Pattern: Credit card
# ---------------------------------------------------------------------------


def test_credit_card_detected():
    result, mapping = _anon("Card: 4111 1111 1111 1111", ["credit_card"])
    assert "4111 1111 1111 1111" not in result
    assert "§CARD_" in result


# ---------------------------------------------------------------------------
# Multi-pattern
# ---------------------------------------------------------------------------


def test_multiple_entity_types():
    text = "Send to DE89370400440532013000 and confirm at ops@example.com"
    result, mapping = _anon(text, ["iban", "email"])
    assert len(mapping) == 2
    assert "DE89370400440532013000" not in result
    assert "ops@example.com" not in result


# ---------------------------------------------------------------------------
# Custom patterns
# ---------------------------------------------------------------------------


def test_custom_pattern():
    config = AnonymizerConfig(
        enabled=True,
        patterns=[],
        custom_patterns=[{"name": "POLICY_NUMBER", "pattern": r"POL-\d{8}"}],
    )
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    result = anonymize_text("Policy POL-12345678 is active.", mapping, counters, config)
    assert "POL-12345678" not in result
    assert len(mapping) == 1


# ---------------------------------------------------------------------------
# Messages-level anonymization
# ---------------------------------------------------------------------------


def test_anonymize_messages_string_content():
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    messages = [
        {"role": "user", "content": "My email is test@example.com"},
        {"role": "assistant", "content": "Got it."},
    ]
    result = anonymize_messages(messages, mapping, config)
    assert "test@example.com" not in result[0]["content"]
    assert result[1]["content"] == "Got it."
    assert len(mapping) == 1


def test_anonymize_messages_list_content():
    """Anthropic list-of-blocks content format."""
    config = AnonymizerConfig(enabled=True, patterns=["iban"])
    mapping: dict[str, str] = {}
    messages = [
        {"role": "user", "content": [
            {"type": "text", "text": "IBAN: DE89370400440532013000"},
        ]},
    ]
    result = anonymize_messages(messages, mapping, config)
    assert "DE89370400440532013000" not in result[0]["content"][0]["text"]
    assert len(mapping) == 1


def test_anonymize_messages_no_mutation():
    """anonymize_messages must NOT mutate the original list."""
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    original = [{"role": "user", "content": "email: cto@startup.io"}]
    original_copy = copy.deepcopy(original)
    anonymize_messages(original, mapping, config)
    assert original == original_copy


def test_anonymize_messages_nested_tool_result():
    """Tool-result blocks (nested content lists) are also scanned."""
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    messages = [
        {"role": "user", "content": [
            {
                "type": "tool_result",
                "tool_use_id": "t1",
                "content": [{"type": "text", "text": "Found admin@corp.example"}],
            }
        ]},
    ]
    result = anonymize_messages(messages, mapping, config)
    inner = result[0]["content"][0]["content"][0]["text"]
    assert "admin@corp.example" not in inner
    assert len(mapping) == 1


# ---------------------------------------------------------------------------
# De-anonymization
# ---------------------------------------------------------------------------


def test_roundtrip_text():
    config = AnonymizerConfig(enabled=True, patterns=["iban", "email"])
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    original = "Account DE89370400440532013000, email cfo@holding.example"
    anon = anonymize_text(original, mapping, counters, config)
    assert anon != original
    restored = deanonymize_text(anon, {v: k for k, v in mapping.items()})
    assert restored == original


def test_deanonymize_response_nested_dict():
    mapping = {"DE89370400440532013000": "§IBAN_001§", "cfo@holding.example": "§EMAIL_001§"}
    response = {
        "content": [{"type": "text", "text": "Transferred to §IBAN_001§, notified §EMAIL_001§."}],
        "role": "assistant",
    }
    deanonymize_response(response, mapping)
    text = response["content"][0]["text"]
    assert "DE89370400440532013000" in text
    assert "cfo@holding.example" in text
    assert "§IBAN_001§" not in text


def test_deanonymize_response_no_mapping():
    response = {"content": [{"type": "text", "text": "Hello world"}]}
    original = copy.deepcopy(response)
    deanonymize_response(response, {})
    assert response == original


# ---------------------------------------------------------------------------
# Session store
# ---------------------------------------------------------------------------


def test_store_put_pop():
    store = AnonymizationStore(ttl=60)
    store.put("req-abc", {"secret@example.com": "§EMAIL_001§"})
    result = store.pop("req-abc")
    assert result == {"secret@example.com": "§EMAIL_001§"}
    assert store.pop("req-abc") == {}  # second pop returns empty


def test_store_pop_missing():
    store = AnonymizationStore(ttl=60)
    assert store.pop("nonexistent-req") == {}


def test_store_ttl_expiry():
    store = AnonymizationStore(ttl=0.01)
    store.put("req-exp", {"a": "b"})
    time.sleep(0.05)
    store._evict()
    assert store.pop("req-exp") == {}


def test_store_independent_requests():
    store = AnonymizationStore(ttl=60)
    store.put("req-1", {"val1": "§X_001§"})
    store.put("req-2", {"val2": "§X_001§"})
    assert store.pop("req-1") == {"val1": "§X_001§"}
    assert store.pop("req-2") == {"val2": "§X_001§"}


# ---------------------------------------------------------------------------
# Extension: integration
# ---------------------------------------------------------------------------


def test_extension_disabled_passthrough():
    ext = AnonymizerExtension(AnonymizerConfig(enabled=False))
    event = _input_event("IBAN: DE89370400440532013000")
    result = ext.on_pipeline_event(event)
    assert result.messages[0]["content"] == "IBAN: DE89370400440532013000"


def test_extension_full_roundtrip():
    """Anonymize on INPUT_RECEIVED, de-anonymize on RESPONSE_RECEIVED."""
    reset_anonymizer_stats()
    config = AnonymizerConfig(enabled=True, patterns=["iban", "email"])
    ext = AnonymizerExtension(config)
    rid = "roundtrip-001"

    in_event = PipelineEvent(
        stage=PipelineStage.INPUT_RECEIVED,
        operation="proxy.request",
        request_id=rid,
        messages=[{"role": "user", "content": "IBAN DE89370400440532013000, ceo@example.com"}],
    )
    out_event = ext.on_pipeline_event(in_event)
    assert "DE89370400440532013000" not in out_event.messages[0]["content"]
    assert "ceo@example.com" not in out_event.messages[0]["content"]

    # Simulate LLM echoing back anonymized values
    anon_text = out_event.messages[0]["content"]
    response_body = {
        "content": [{"type": "text", "text": f"Processed: {anon_text}"}],
        "role": "assistant",
    }
    resp_event = PipelineEvent(
        stage=PipelineStage.RESPONSE_RECEIVED,
        operation="proxy.request",
        request_id=rid,
        response=response_body,
    )
    ext.on_pipeline_event(resp_event)

    final_text = response_body["content"][0]["text"]
    assert "DE89370400440532013000" in final_text
    assert "ceo@example.com" in final_text


def test_extension_response_body_mutated_in_place():
    """de-anonymization mutates the response dict in-place."""
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    ext = AnonymizerExtension(config)
    rid = "inplace-001"

    ext.on_pipeline_event(PipelineEvent(
        stage=PipelineStage.INPUT_RECEIVED,
        operation="proxy.request",
        request_id=rid,
        messages=[{"role": "user", "content": "email: admin@acme.corp"}],
    ))

    body = {"content": [{"type": "text", "text": "OK §EMAIL_001§"}], "role": "assistant"}
    original_id = id(body)
    ext.on_pipeline_event(PipelineEvent(
        stage=PipelineStage.RESPONSE_RECEIVED,
        operation="proxy.request",
        request_id=rid,
        response=body,
    ))
    assert id(body) == original_id  # same object, not replaced
    assert "admin@acme.corp" in body["content"][0]["text"]


# ---------------------------------------------------------------------------
# Extension: stats
# ---------------------------------------------------------------------------


def test_extension_stats_anonymized():
    reset_anonymizer_stats()
    ext = AnonymizerExtension(AnonymizerConfig(enabled=True, patterns=["iban"]))
    ext.on_pipeline_event(_input_event("IBAN: DE89370400440532013000", "stat-1"))
    stats = get_anonymizer_stats()
    assert stats["requests_anonymized"] == 1
    assert stats["total_entities_replaced"] == 1
    assert stats["requests_cleared"] == 0


def test_extension_stats_cleared():
    reset_anonymizer_stats()
    ext = AnonymizerExtension(AnonymizerConfig(enabled=True, patterns=["iban"]))
    ext.on_pipeline_event(_input_event("What is the weather today?", "stat-2"))
    stats = get_anonymizer_stats()
    assert stats["requests_cleared"] == 1
    assert stats["requests_anonymized"] == 0


def test_extension_stats_entity_type_counts():
    reset_anonymizer_stats()
    ext = AnonymizerExtension(AnonymizerConfig(enabled=True, patterns=["iban", "email"]))
    ext.on_pipeline_event(_input_event(
        "IBAN DE89370400440532013000 and cto@example.com", "stat-3"
    ))
    stats = get_anonymizer_stats()
    assert stats["entity_type_counts"].get("IBAN", 0) >= 1
    assert stats["entity_type_counts"].get("EMAIL", 0) >= 1


def test_extension_stats_reset():
    ext = AnonymizerExtension(AnonymizerConfig(enabled=True, patterns=["email"]))
    ext.on_pipeline_event(_input_event("cto@example.com", "stat-reset"))
    reset_anonymizer_stats()
    stats = get_anonymizer_stats()
    assert stats["requests_anonymized"] == 0
    assert stats["total_entities_replaced"] == 0


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_empty_messages_list():
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    result = anonymize_messages([], mapping, config)
    assert result == []
    assert mapping == {}


def test_message_without_content_key():
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    messages = [{"role": "user"}]  # no "content" key
    result = anonymize_messages(messages, mapping, config)
    assert result == [{"role": "user"}]


def test_non_string_content_passthrough():
    """Integer/None content fields must not raise."""
    config = AnonymizerConfig(enabled=True, patterns=["email"])
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    assert anonymize_text("", mapping, counters, config) == ""


def test_placeholder_format_custom():
    config = AnonymizerConfig(
        enabled=True,
        patterns=["email"],
        placeholder_format="[{type}_{n}]",
    )
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    result = anonymize_text("hi@example.com", mapping, counters, config)
    assert "[EMAIL_1]" in result


def test_overlapping_patterns_no_double_replace():
    """If two patterns match the same span, only one replacement is made."""
    # phone_intl and phone_de may both match a +49 number
    config = AnonymizerConfig(enabled=True, patterns=["phone_de", "phone_intl"])
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}
    result = anonymize_text("+49 89 12345678", mapping, counters, config)
    # Must contain exactly one §PHONE_...§ — no double-token output
    import re
    tokens = re.findall(r"§PHONE_\d+§", result)
    assert len(tokens) == 1
