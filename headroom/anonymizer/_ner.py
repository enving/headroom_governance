"""NER backends for contextual PII detection.

Two backends are supported:
- spaCy  — fast, local, deterministic (~1-10 ms per message).
           Requires: pip install spacy && python -m spacy download de_core_news_sm
- Ollama — uses a local LLM for fuzzy / contextual detection.
           Requires Ollama running locally with a suitable model pulled.
           Adds ~200-800 ms latency; only recommended for high-sensitivity flows.

Each function returns a list of (char_start, char_end, label) spans.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# spaCy backend
# ---------------------------------------------------------------------------

_spacy_cache: dict[str, Any] = {}

_SPACY_LABEL_MAP = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "ORG": "ORG",
    "LOC": "LOCATION",
    "GPE": "LOCATION",
    "MISC": "OTHER",
}


def _load_spacy(model_name: str) -> Any:
    if model_name in _spacy_cache:
        return _spacy_cache[model_name]
    try:
        import spacy

        nlp = spacy.load(model_name)
        _spacy_cache[model_name] = nlp
        logger.info("anonymizer: loaded spaCy model %r", model_name)
        return nlp
    except OSError:
        logger.warning(
            "anonymizer: spaCy model %r not found. "
            "Install with: python -m spacy download %s",
            model_name,
            model_name,
        )
        return None
    except ImportError:
        logger.warning(
            "anonymizer: spacy not installed. "
            "Install with: pip install spacy"
        )
        return None


def spacy_ner_spans(text: str, model_name: str) -> list[tuple[int, int, str]]:
    """Return (start, end, label) spans from spaCy NER."""
    nlp = _load_spacy(model_name)
    if nlp is None:
        return []
    try:
        doc = nlp(text)
        return [
            (ent.start_char, ent.end_char, _SPACY_LABEL_MAP.get(ent.label_, ent.label_))
            for ent in doc.ents
        ]
    except Exception as exc:
        logger.warning("anonymizer: spaCy NER failed: %s", exc)
        return []


# ---------------------------------------------------------------------------
# Ollama backend
# ---------------------------------------------------------------------------

_OLLAMA_SYSTEM = (
    "You extract PII from text. "
    "Return ONLY a JSON array of objects with keys "
    '"text" (exact matched string) and '
    '"type" (one of: PERSON, ORG, LOCATION, PHONE, EMAIL, ID_NUMBER, OTHER). '
    "If nothing found return []. No explanations."
)


def ollama_ner_spans(text: str, model: str, base_url: str, system_prompt: str = "") -> list[tuple[int, int, str]]:
    """Call Ollama /api/generate to extract PII. Returns (start, end, label) list."""
    prompt = f"Extract PII from:\n\n{text[:4000]}"
    payload = json.dumps(
        {
            "model": model,
            "system": system_prompt.strip() or _OLLAMA_SYSTEM,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode()
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read())
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        logger.warning("anonymizer: Ollama NER request failed: %s", exc)
        return []

    raw = body.get("response", "").strip()
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        entities = json.loads(match.group())
    except json.JSONDecodeError as exc:
        logger.warning("anonymizer: Ollama NER JSON parse failed: %s", exc)
        return []

    spans: list[tuple[int, int, str]] = []
    for ent in entities:
        entity_text = ent.get("text", "")
        entity_type = ent.get("type", "OTHER")
        if not entity_text:
            continue
        start = 0
        while True:
            idx = text.find(entity_text, start)
            if idx == -1:
                break
            spans.append((idx, idx + len(entity_text), entity_type))
            start = idx + len(entity_text)
    return spans
