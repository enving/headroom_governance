"""Streaming-safe de-anonymization for SSE text_delta events.

Tokens like §IBAN_001§ may be split across SSE chunks.  StreamingDeanonymizer
buffers partial tokens at the tail of each chunk and flushes them once the
closing § arrives.
"""
from __future__ import annotations

import json
import re

# Partial token: a § that has not yet been closed by another §
_PARTIAL_TOKEN_RE = re.compile(r"§[A-Z_0-9]*$")


class StreamingDeanonymizer:
    """Stateful de-anonymizer for chunked SSE streams."""

    def __init__(self, reverse_mapping: dict[str, str]) -> None:
        # reverse_mapping: token → original, e.g. {"§IBAN_001§": "DE89..."}
        self._reverse = reverse_mapping
        self._buf = ""

    def feed(self, text: str) -> str:
        """Feed one text_delta chunk; return the safe-to-forward text."""
        if not self._reverse:
            return text

        self._buf += text

        partial = _PARTIAL_TOKEN_RE.search(self._buf)
        if partial:
            safe = self._buf[: partial.start()]
            self._buf = self._buf[partial.start() :]
        else:
            safe = self._buf
            self._buf = ""

        return self._replace(safe)

    def flush(self) -> str:
        """Flush remaining buffer (call once at stream end)."""
        remaining = self._replace(self._buf)
        self._buf = ""
        return remaining

    def _replace(self, text: str) -> str:
        if not text:
            return text
        for token, original in sorted(self._reverse.items(), key=lambda x: -len(x[0])):
            text = text.replace(token, original)
        return text


def deanonymize_sse_chunk(
    chunk_bytes: bytes,
    deanonymizer: StreamingDeanonymizer,
) -> bytes:
    """Process a raw SSE chunk, de-anonymizing text_delta content in place.

    Returns the (possibly modified) chunk bytes.  Non-text_delta events are
    passed through unchanged.
    """
    if not chunk_bytes or deanonymizer is None:
        return chunk_bytes

    try:
        text = chunk_bytes.decode("utf-8")
    except UnicodeDecodeError:
        # Cannot safely parse — pass through verbatim
        return chunk_bytes

    if "text_delta" not in text:
        return chunk_bytes

    lines = text.split("\n")
    modified = False
    new_lines: list[str] = []

    for line in lines:
        if line.startswith("data: "):
            try:
                payload = json.loads(line[6:])
                delta = payload.get("delta", {})
                if delta.get("type") == "text_delta" and "text" in delta:
                    original_text = delta["text"]
                    new_text = deanonymizer.feed(original_text)
                    if new_text != original_text:
                        delta["text"] = new_text
                        payload["delta"] = delta
                        line = "data: " + json.dumps(payload, ensure_ascii=False)
                        modified = True
            except (json.JSONDecodeError, KeyError):
                pass
        new_lines.append(line)

    if not modified:
        return chunk_bytes

    return "\n".join(new_lines).encode("utf-8")
