"""AnonymizerConfig — loaded from env vars or passed directly."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

ENABLED_PATTERNS_DEFAULT = [
    "iban",
    "isin",
    "email",
    "phone_de",
    "phone_intl",
    "ip4",
    "ip6",
    "credit_card",
]


@dataclass
class AnonymizerConfig:
    enabled: bool = False
    patterns: list[str] = field(default_factory=lambda: list(ENABLED_PATTERNS_DEFAULT))
    placeholder_format: str = "§{type}_{n:03d}§"
    ner_backend: str = "none"          # "none" | "spacy" | "ollama"
    spacy_model: str = "de_core_news_sm"
    ollama_model: str = "llama3.2:3b"
    ollama_url: str = "http://localhost:11434"
    ollama_system_prompt: str = ""     # "" = use built-in default
    audit_log: str = ""                # path to JSONL file, "" = disabled
    custom_patterns: list[dict] = field(default_factory=list)  # {"name": str, "pattern": str}

    @classmethod
    def from_env(cls) -> AnonymizerConfig:
        cfg = cls()
        if os.environ.get("HEADROOM_ANON", "").lower() in ("1", "true", "yes", "on"):
            cfg.enabled = True
        if p := os.environ.get("HEADROOM_ANON_PATTERNS"):
            cfg.patterns = [x.strip() for x in p.split(",") if x.strip()]
        if fmt := os.environ.get("HEADROOM_ANON_PLACEHOLDER_FORMAT"):
            cfg.placeholder_format = fmt
        if backend := os.environ.get("HEADROOM_ANON_NER"):
            cfg.ner_backend = backend.lower()
        if model := os.environ.get("HEADROOM_ANON_SPACY_MODEL"):
            cfg.spacy_model = model
        if model := os.environ.get("HEADROOM_ANON_OLLAMA_MODEL"):
            cfg.ollama_model = model
        if url := os.environ.get("HEADROOM_ANON_OLLAMA_URL"):
            cfg.ollama_url = url
        if sys_prompt := os.environ.get("HEADROOM_ANON_OLLAMA_SYSTEM"):
            cfg.ollama_system_prompt = sys_prompt
        if path := os.environ.get("HEADROOM_ANON_AUDIT_LOG"):
            cfg.audit_log = path
        return cfg
