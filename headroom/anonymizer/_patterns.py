"""Built-in PII regex patterns for the anonymizer."""
from __future__ import annotations

import re

# (pattern_name, compiled_regex, entity_type_label)
BUILTIN_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    # IBAN: e.g. DE89370400440532013000
    (
        "iban",
        re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
        "IBAN",
    ),
    # ISIN: 2-letter country code + 9 alphanumeric + 1 digit check
    (
        "isin",
        re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b"),
        "ISIN",
    ),
    # Email address
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "EMAIL",
    ),
    # German phone: +49 / 0049 / leading 0, with optional separators
    (
        "phone_de",
        re.compile(
            r"(?<!\d)(\+49|0049|0)[\s\-./]?(\d{2,5})[\s\-./]?(\d{2,9})"
            r"(?:\s?(?:ext|x|Ext\.?)\s?\d{1,5})?(?!\d)"
        ),
        "PHONE",
    ),
    # International phone: + country code + 7-14 digits with optional separators
    (
        "phone_intl",
        re.compile(
            r"(?<!\d)\+(?:[1-9]\d{0,2})[\s\-./]?(?:\d[\s\-./]?){7,14}\d(?!\d)"
        ),
        "PHONE",
    ),
    # IPv4 address
    (
        "ip4",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
        ),
        "IP",
    ),
    # IPv6 address (common forms)
    (
        "ip6",
        re.compile(
            r"(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
            r"|(?:[0-9a-fA-F]{1,4}:){1,7}:"
            r"|::(?:[0-9a-fA-F]{1,4}:){0,6}[0-9a-fA-F]{1,4}"
        ),
        "IP",
    ),
    # Credit card (Visa/MC/Amex/Discover) with optional spaces/dashes
    (
        "credit_card",
        re.compile(
            r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6011)"
            r"[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b"
        ),
        "CARD",
    ),
]

PATTERN_REGISTRY: dict[str, tuple[re.Pattern, str]] = {
    name: (pat, label) for name, pat, label in BUILTIN_PATTERNS
}
