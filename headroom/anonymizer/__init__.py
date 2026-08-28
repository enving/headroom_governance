"""Headroom Anonymizer — enterprise PII anonymization for the proxy pipeline.

Quick start:
    HEADROOM_ANON=1 headroom proxy --port 8787

Advanced:
    from headroom.anonymizer import AnonymizerExtension, AnonymizerConfig
    ext = AnonymizerExtension(AnonymizerConfig(
        enabled=True,
        patterns=["iban", "isin", "email"],
        ner_backend="spacy",   # or "ollama"
        audit_log="./anon-audit.jsonl",
    ))
"""
from .extension import AnonymizerExtension, get_anonymizer_stats, reset_anonymizer_stats
from ._config import AnonymizerConfig

__all__ = [
    "AnonymizerExtension",
    "AnonymizerConfig",
    "get_anonymizer_stats",
    "reset_anonymizer_stats",
]
