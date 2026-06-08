# Telegram Product — Setup & Contracts

Multi-tenant Telegram interface for the Zara personal AI memory agent.

## What this adds

| Component | Purpose |
|---|---|
| `bot/telegram_auth.py` | HMAC-SHA256 Telegram initData validation |
| `bot/sessions.py` | SQLite/PostgreSQL sessions and cross-worker turn serialization |
| `api/routes/telegram.py` | `POST /api/telegram/auth` — issues signed session token |
| `api/routes/research.py` | `POST /api/research` — safe web research with citations |
| `api/routes/graph.py` | `GET /api/graph/mini` — tenant-scoped memory graph for Mini App |
| `api/deps.py` | `require_telegram_tenant()` FastAPI dependency |
| `api/services/memory_protocol.py` | Protocol + fake adapters for tests |
| `api/services/research.py` | SSRF-safe HTTP research engine |
| `bot/main.py` | Telegram bot with i18n (uz/ru/en) and Mini App menu button |
| `web/src/i18n.ts` | UI string translations (uz/ru/en) |
| `web/src/api.ts` | Auto-attaches `X-Telegram-InitData` header inside Mini App |
| `web/src/pages/Graph.tsx` | Mini App mode with tenant-scoped graph + node details |

## Quick start

```bash
# 1. Copy env and fill in values
cp .env.telegram.example .env.telegram
# Then add the vars from .env.telegram to .env (or export them)

# 2. Install dependencies
pip install -r requirements.txt -r requirements-telegram.txt

# 3. Start the API
uvicorn api.main:app --reload --port 8000

# 4. Start the bot
python -m bot.main

# 5. Build the frontend
cd web && npm install && npm run build
# Serve the build/ dir behind HTTPS and set MINI_APP_URL to its URL.
```

## Security contracts

### tenant_id is never trusted from the browser

The `tenant_id` is **always** derived on the server from the validated
`X-Telegram-InitData` header:

```
Telegram → initData (HMAC-signed) → validate_init_data() → TenantService → tenant_id
```

- `GET /api/graph/mini?tenant_id=tg:123` — the query param is **ignored**.
- The `require_telegram_tenant()` FastAPI dependency raises HTTP 401 if the
  header is absent, expired (> 1 hour), or has an invalid HMAC.

### SSRF protection

`api/services/research.py` resolves every hostname before making an HTTP
request and raises `PrivateNetworkError` if any resolved IP is in:

| Range | Reason |
|---|---|
| 127.0.0.0/8, ::1 | Loopback |
| 10.0.0.0/8 | RFC-1918 |
| 172.16.0.0/12 | RFC-1918 |
| 192.168.0.0/16 | RFC-1918 |
| 169.254.0.0/16, fe80::/10 | Link-local |
| fc00::/7 | IPv6 ULA |

### Sequential per-tenant turns

Messages from the same `tenant_id` are serialized via an asyncio lock locally.
With PostgreSQL, the same context also holds a PostgreSQL advisory lock, so
different API or bot processes cannot race the same tenant. Different tenants
still run concurrently.

## Running tests

```bash
pytest tests/telegram tests/product_api tests/research -v
```

## API reference

### `POST /api/telegram/auth`

Validates Telegram initData and issues an HMAC-signed stateless session token.

**Request:**
```json
{ "init_data": "<window.Telegram.WebApp.initData>" }
```

**Response 200:**
```json
{
  "token": "...",
  "tenant_id": "opaque-stable-uuid",
  "user": { "user_id": 123456789, "first_name": "Akmal", ... },
  "expires_in": 86400
}
```

**Errors:** 401 if initData is invalid/expired, 503 if bot not configured.

---

### `GET /api/graph/mini`

Returns the authenticated tenant's memory graph.

**Headers:** `X-Telegram-InitData: <raw initData>`

**Query params:**
- `node_type` — filter by type (person/project/task/event/fact/preference)
- `search` — substring filter on label
- `limit` — max nodes (1–300, default 300)

**Response 200:**
```json
{
  "tenant_id": "opaque-stable-uuid",
  "nodes": [{ "id": "...", "type": "person", "label": "Alice", "confidence": 0.9 }],
  "edges": [{ "id": "...", "source": "...", "target": "...", "type": "knows" }]
}
```

**Errors:** 401 if header missing or invalid.

---

### `POST /api/research`

Safe web research with cited sources.

**Request:**
```json
{ "query": "latest Python release" }
```

**Response 200:**
```json
{
  "query": "latest Python release",
  "answer": "Research results for: ...",
  "sources": [
    { "title": "...", "url": "https://...", "excerpt": "...", "retrieved_at": "2026-06-07T..." }
  ]
}
```
