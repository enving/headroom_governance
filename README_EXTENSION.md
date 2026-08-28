# Headroom Enterprise Anonymizer Extension

> **PII anonymization for the headroom proxy — real data never leaves your infrastructure.**

---

## Executive Summary

When employees use AI coding assistants (Claude Code, Cursor, Copilot) or chat tools, every prompt is sent to a third-party LLM provider (Anthropic, OpenAI, etc.). If a prompt accidentally contains sensitive data — bank account numbers, ISINs, email addresses, internal IP addresses — that data leaves the company.

This extension adds a **transparent anonymization layer** to the [headroom](https://github.com/headroomlabs-ai/headroom) proxy. It intercepts every request before it reaches the provider, replaces sensitive values with placeholder tokens, and then restores the original values in the LLM's response — completely invisible to the end user.

**The LLM never sees the real data. The real data never leaves your network.**

---

## How It Works

```
Employee's AI agent (Claude Code, Cursor, Copilot …)
        │
        │  Prompt: "Analyse contract with customer, IBAN DE89370400440532013000,
        │           contact cfo@example.com, server at 10.0.1.42"
        ▼
┌──────────────────────────────────────────────────────────────┐
│  headroom Enterprise Proxy  (runs on-prem / cloud VM)        │
│                                                              │
│  ➊  Anonymizer (PRE-SEND)                                   │
│     DE89370400440532013000  →  §IBAN_001§                    │
│     cfo@example.com         →  §EMAIL_001§                   │
│     10.0.1.42               →  §IP_001§                      │
│     Mapping stored locally, scoped to this request           │
│                                                              │
│  ➋  Compression (existing headroom feature)                  │
│     Reduces token count by 50–90% (cost saving)             │
│                                                              │
│  ➌  De-anonymizer (POST-RESPONSE)                            │
│     §IBAN_001§  →  DE89370400440532013000   (transparent)    │
└──────────────────────────────────────────────────────────────┘
        │
        │  Anonymized prompt: "Analyse contract with customer,
        │  §IBAN_001§, §EMAIL_001§, server at §IP_001§"
        ▼
  LLM Provider (Anthropic / OpenAI / Bedrock …)
  ← Response restored before reaching the employee
```

**Key properties:**
- **Reversible** — the employee sees real values in the response, not tokens
- **Zero-latency path** — regex matching adds < 2 ms per request
- **Stateless per request** — mappings are scoped to one request/response cycle
- **Optional NER** — spaCy or Ollama for fuzzy entity detection (person names, organisations)
- **Audit log** — every anonymization event can be written to a JSONL file for compliance

---

## Built-in PII Patterns

| Pattern key    | Detects                                    | Example match                  |
|----------------|--------------------------------------------|--------------------------------|
| `iban`         | IBAN bank account numbers                  | `DE89370400440532013000`       |
| `isin`         | ISIN securities identifiers                | `US0231351067`                 |
| `email`        | Email addresses                            | `cfo@example.com`              |
| `phone_de`     | German phone numbers (+49, 0049, leading 0)| `+49 89 12345678`              |
| `phone_intl`   | International phone numbers (+country code)| `+1 800 555 0100`              |
| `ip4`          | IPv4 addresses                             | `192.168.1.100`                |
| `ip6`          | IPv6 addresses                             | `fe80::1`                      |
| `credit_card`  | Visa/MC/Amex card numbers                  | `4111 1111 1111 1111`          |

All defaults can be overridden — disable patterns you don't need, or add custom ones (e.g. employee IDs, internal ticket numbers).

---

## Quick Start — 3 Commands

```bash
# 1. Install headroom (if not already installed)
pip install "headroom-ai[all]"

# 2. Start the proxy with anonymization enabled
HEADROOM_ANON=1 headroom proxy --port 8787

# 3. Point your AI agent at the proxy
ANTHROPIC_BASE_URL=http://localhost:8787 claude
```

That's it. Watch the dashboard at `http://localhost:8787/dashboard` to see PII stats in real time.

---

## Configuration Reference

All settings are read from environment variables on startup.

| Variable                           | Default                     | Description                                              |
|------------------------------------|-----------------------------|----------------------------------------------------------|
| `HEADROOM_ANON`                    | `0`                         | Set to `1` to enable anonymization                       |
| `HEADROOM_ANON_PATTERNS`           | all built-in patterns       | Comma-separated list of pattern keys to activate         |
| `HEADROOM_ANON_PLACEHOLDER_FORMAT` | `§{type}_{n:03d}§`          | Token format (`{type}` = entity type, `{n}` = counter)   |
| `HEADROOM_ANON_NER`                | `none`                      | NER backend: `none`, `spacy`, or `ollama`                |
| `HEADROOM_ANON_SPACY_MODEL`        | `de_core_news_sm`           | spaCy model name (when NER=spacy)                        |
| `HEADROOM_ANON_OLLAMA_MODEL`       | `llama3.2:3b`               | Ollama model (when NER=ollama)                           |
| `HEADROOM_ANON_OLLAMA_URL`         | `http://localhost:11434`    | Ollama API base URL (when NER=ollama)                    |
| `HEADROOM_ANON_OLLAMA_SYSTEM`      | *(built-in default)*        | Override the system prompt sent to Ollama for NER        |
| `HEADROOM_ANON_AUDIT_LOG`          | *(disabled)*                | Path to JSONL audit log file                             |

**Examples:**

```bash
# Only IBAN and ISIN, no NER
HEADROOM_ANON=1 HEADROOM_ANON_PATTERNS=iban,isin headroom proxy --port 8787

# Full NER with German spaCy model + audit log
HEADROOM_ANON=1 \
HEADROOM_ANON_NER=spacy \
HEADROOM_ANON_SPACY_MODEL=de_core_news_sm \
HEADROOM_ANON_AUDIT_LOG=/var/log/headroom/anon-audit.jsonl \
headroom proxy --port 8787

# NER via local Ollama (llama3.2:3b)
HEADROOM_ANON=1 \
HEADROOM_ANON_NER=ollama \
HEADROOM_ANON_OLLAMA_MODEL=llama3.2:3b \
headroom proxy --port 8787
```

---

## NER Backends

Regex patterns catch structured PII (IBANs, emails, IPs) very reliably. For unstructured PII (person names, company names, internal project names), two NER backends are available:

### spaCy (recommended for production)

Fast, local, deterministic. Adds ~1–10 ms per message depending on length.

```bash
pip install spacy
python -m spacy download de_core_news_sm   # German
python -m spacy download en_core_web_sm    # English

HEADROOM_ANON_NER=spacy headroom proxy --port 8787
```

### Ollama (flexible, contextual)

Uses a local LLM for contextual PII detection. Useful for domain-specific entities (internal IDs, project names, code names). Adds ~200–800 ms latency.

```bash
# Pull a small model
ollama pull llama3.2:3b

HEADROOM_ANON_NER=ollama \
HEADROOM_ANON_OLLAMA_MODEL=llama3.2:3b \
headroom proxy --port 8787
```

#### Custom system prompt

The default system prompt tells the model to extract standard PII types (PERSON, ORG, LOCATION, PHONE, EMAIL, ID_NUMBER). Override it to detect domain-specific entities:

```bash
HEADROOM_ANON_OLLAMA_SYSTEM='You extract sensitive internal identifiers from text. \
Return ONLY a JSON array of {"text": "...", "type": "CONTRACT_NR|EMPLOYEE_ID|PROJECT_CODE|PERSON|ORG"} objects. \
If nothing found return []. No explanations.' \
HEADROOM_ANON_NER=ollama headroom proxy --port 8787
```

The system prompt can also be edited live in the dashboard under PII Anonymization → NER backend → Ollama settings.

> **Note:** Ollama NER is best suited for non-interactive batch flows. For real-time chat use, stick with regex + spaCy.

---

## Dashboard

The headroom dashboard at `http://localhost:8787/dashboard` gains a new **PII Anonymization** tile when the extension is active:

```
┌─────────────────────────────────────────────────┐
│  🔒 PII Anonymization                  Enterprise│
│                                                  │
│  Prompts anonymized   Prompts cleared  Entities  │
│       247                  1,803        891      │
│  (contained PII)      (no PII found)  (total)   │
│                                                  │
│  IBAN: 112  EMAIL: 89  PHONE: 44  ISIN: 31      │
└─────────────────────────────────────────────────┘
```

- **Prompts anonymized** — requests that contained at least one PII match
- **Prompts cleared** — requests fully processed but no PII detected
- **Entities replaced** — total substitutions made across all requests
- **Entity type breakdown** — shows which categories appear most often

### Configure panel

Click **Configure** to open the interactive config panel:

- **Pattern toggles** — enable/disable individual regex patterns without restart
- **Custom patterns** — add your own regex rules (e.g. `VERTRAGSNR` / `VTR-\d{6}`)
- **NER backend selector** — switch between `Aus` (off), `spaCy`, and `Ollama` live; a status line shows what is currently active
- **▶ Testen button** — runs a sample German sentence through the full pipeline (regex + active NER backend) and shows the anonymized result and detected entity types
- **Ollama settings** — when Ollama is selected: model name, URL, and an editable system-prompt textarea (empty = use built-in default)

---

## Local Deployment (Docker / Colima)

For local testing or single-machine use:

```bash
# Copy and fill in .env
cp .env.example .env

# Build and start (Colima must be running)
docker-compose -f docker-compose.anonymizer.yml up -d --build

# Point Claude Code at the proxy
ANTHROPIC_BASE_URL=http://localhost:8787 claude
```

Dashboard: [http://localhost:8787/dashboard](http://localhost:8787/dashboard)

For full setup instructions and Ollama NER config see **[COLIMA_SETUP.md](./COLIMA_SETUP.md)**.

---

## Enterprise Deployment (Cloud VM)

For company-wide use, deploy the proxy on a dedicated VM accessible to all employees over the internal network.

```yaml
# docker-compose.yml (example)
services:
  headroom:
    image: ghcr.io/headroomlabs-ai/headroom:latest
    environment:
      HEADROOM_ANON: "1"
      HEADROOM_ANON_PATTERNS: "iban,isin,email,phone_de,phone_intl,ip4,credit_card"
      HEADROOM_ANON_NER: "spacy"
      HEADROOM_ANON_SPACY_MODEL: "de_core_news_sm"
      HEADROOM_ANON_AUDIT_LOG: "/data/anon-audit.jsonl"
    ports:
      - "8787:8787"
    volumes:
      - headroom-data:/data
```

Employees then set a single environment variable in their shell profile or IDE:

```bash
export ANTHROPIC_BASE_URL=http://headroom.internal:8787
```

No other changes required. Every AI tool that speaks the OpenAI/Anthropic API protocol will automatically use the anonymizing proxy.

---

## GDPR / Compliance Notes

- **Data minimisation** — sensitive values are replaced before leaving the internal network, satisfying Art. 25 GDPR (data protection by design)
- **Purpose limitation** — the LLM only receives pseudonymised data; the re-identification mapping exists only for the duration of one request/response cycle (~seconds)
- **Audit trail** — the optional JSONL audit log records timestamp, request ID, entity count, entity types, provider, and model — never the actual values
- **Local processing** — all anonymization logic runs inside your infrastructure; no third-party service is called for the anonymization step itself
- **Mapping TTL** — session mappings expire after 30 minutes (configurable); no persistent storage of real values

---

## Performance

Measured on a 2024 MacBook Pro (M3) with typical LLM prompts (~2,000 tokens):

| Mode              | Added latency (p50) | Added latency (p99) |
|-------------------|--------------------:|--------------------:|
| Regex only        | < 1 ms              | 2 ms                |
| Regex + spaCy NER | 3–8 ms              | 15 ms               |
| Regex + Ollama NER| 200–400 ms          | 800 ms              |

headroom's compression (already existing) saves 50–90% of tokens, which **reduces provider latency** far more than anonymization adds. Net effect: typically faster and cheaper than a direct connection.

---

## Runtime Configuration API

All anonymizer settings can be changed at runtime without restarting the proxy — useful for toggling patterns, adding company-specific rules, or integrating with external dashboards.

### Admin endpoint (loopback only)

```bash
# View current config
curl http://localhost:8787/admin/anon/config

# Toggle a pattern off at runtime
curl -X POST http://localhost:8787/admin/anon/config \
  -H "Content-Type: application/json" \
  -d '{"patterns": ["iban", "isin", "email"]}'
```

### Public API (`/api/v1/anon/*`)

The public endpoints are rate-limited and optionally API-key protected (`HEADROOM_API_KEY` env var).

```bash
# Dry-run — test anonymization without sending to LLM
curl -X POST http://localhost:8787/api/v1/anon/test \
  -H "Content-Type: application/json" \
  -d '{"text": "Contact ceo@example.com, IBAN DE89370400440532013000"}'
# → {"anonymized":"Contact §EMAIL_001§, §IBAN_001§","entity_count":2,...}

# Add a custom pattern (e.g. internal policy numbers)
curl -X POST http://localhost:8787/api/v1/anon/config \
  -H "Content-Type: application/json" \
  -d '{"custom_patterns": [{"name": "POLICY_NR", "pattern": "POL-\\d{8}"}]}'

# With API key (set HEADROOM_API_KEY in .env)
curl -X POST http://localhost:8787/api/v1/anon/config \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"enabled": true}'
```

This API is designed so external products (customer portals, CI pipelines) can configure their own anonymization profiles without direct server access.

---

## Programmatic Use (Python)

```python
from headroom.anonymizer import AnonymizerExtension, AnonymizerConfig

ext = AnonymizerExtension(AnonymizerConfig(
    enabled=True,
    patterns=["iban", "isin", "email"],
    ner_backend="spacy",
    audit_log="./audit.jsonl",
))

# Pass to the proxy server
from headroom.proxy.server import HeadroomProxy, ProxyConfig
proxy = HeadroomProxy(ProxyConfig(pipeline_extensions=[ext]))
```

---

## Roadmap

| Feature | Status |
|---------|--------|
| Regex patterns (IBAN, ISIN, email, phone, IP, card) | ✅ Done |
| spaCy NER backend | ✅ Done |
| Ollama NER backend | ✅ Done |
| JSONL audit log | ✅ Done |
| Dashboard tile with live stats | ✅ Done |
| Streaming SSE de-anonymization | ✅ Done |
| Runtime config API (`/admin/anon/config`, `/api/v1/anon/*`) | ✅ Done |
| Interactive dashboard toggles (patterns, NER, custom rules) | ✅ Done |
| NER status indicator + live test button in dashboard | ✅ Done |
| Ollama system prompt editable from dashboard | ✅ Done |
| Docker / Colima deployment | ✅ Done |
| Microsoft Presidio integration | 🔜 Planned |
| Audit log retention policy (auto-purge) | 🔜 Planned |
| SIEM integration (syslog / OpenTelemetry export) | 🔜 Planned |
| Per-user / per-team pattern profiles | 🔜 Planned |
| Custom entity allow-lists (don't redact known-safe values) | 🔜 Planned |

---

## Contributing / PR Notes

This extension is implemented as a clean `PipelineExtension` using headroom's existing plugin mechanism (see `headroom/pipeline.py`). It touches:

| File | Change |
|------|--------|
| `headroom/anonymizer/` | New module (self-contained, zero new dependencies for regex mode) |
| `headroom/anonymizer/_config.py` | `AnonymizerConfig` dataclass incl. `ollama_system_prompt` field + `HEADROOM_ANON_OLLAMA_SYSTEM` env var |
| `headroom/anonymizer/_ner.py` | spaCy + Ollama NER backends; Ollama accepts custom system prompt |
| `headroom/proxy/server.py` | Auto-load extension; `/stats`; `/api/v1/anon/config` (GET+POST); `/api/v1/anon/test` (incl. NER) |
| `headroom/dashboard/templates/dashboard.html` | PII tile + config panel: pattern toggles, NER selector with status indicators, test button, Ollama system prompt textarea |
| `Dockerfile.anonymizer` | Alpine-free build using PyPI wheel + overlay; aarch64 / linux/amd64 compatible |
| `docker-compose.anonymizer.yml` | Image tag, build-arg proxy, runtime proxy env vars for outbound connectivity |
| `tests/test_anonymizer.py` | 38 unit and integration tests |

The extension is **opt-in** (requires `HEADROOM_ANON=1`) and **fail-open** — if any anonymization step throws an exception, the original request is passed through unchanged. No existing tests are affected.

---

*Built on [headroom](https://github.com/headroomlabs-ai/headroom) — the context compression layer for AI agents.*
