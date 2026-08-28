# Running with Colima (macOS)

## One-time setup

```bash
brew install colima docker docker-compose
colima start --cpu 2 --memory 4
```

## Start the proxy

```bash
cp .env.example .env
# Edit .env — add your ANTHROPIC_API_KEY at minimum

docker-compose -f docker-compose.anonymizer.yml up -d --build
```

## Use with Claude Code

```bash
ANTHROPIC_BASE_URL=http://localhost:8787 claude
```

## Dashboard

Open http://localhost:8787/dashboard in your browser.

## Public API (for external apps / customer-facing)

```bash
# Test anonymization without sending to LLM
curl -X POST http://localhost:8787/api/v1/anon/test \
  -H "Content-Type: application/json" \
  -d '{"text": "Contact ceo@example.com, IBAN DE89370400440532013000"}'

# With API key auth (set HEADROOM_API_KEY in .env)
curl -X POST http://localhost:8787/api/v1/anon/test \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"text": "..."}'

# Update patterns at runtime
curl -X POST http://localhost:8787/api/v1/anon/config \
  -H "Content-Type: application/json" \
  -d '{"custom_patterns": [{"name": "POLICY_NR", "pattern": "POL-\\d{8}"}]}'
```

## Logs and audit trail

```bash
# Live proxy logs
docker-compose -f docker-compose.anonymizer.yml logs -f

# Anonymization audit log (what was anonymized, when, entity types)
docker exec privaterouter_guardrails cat /data/anon-audit.jsonl
```

## Stop

```bash
docker-compose -f docker-compose.anonymizer.yml down
```

## Enable Ollama NER

If you have Ollama running locally with a model pulled:

```bash
# .env
HEADROOM_ANON_NER=ollama
HEADROOM_ANON_OLLAMA_MODEL=llama3.2:3b

docker-compose -f docker-compose.anonymizer.yml up -d
```

Or toggle it live in the dashboard under "Configure" → NER backend.
