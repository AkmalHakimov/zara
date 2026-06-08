# Agent 2 Brief: Telegram Product, Mini App, and Web Research

## Branch

Use branch:

```text
feature/telegram-product
```

Start from the same clean base commit used by Agent 1. Do not merge Agent 1's
branch while implementing this brief.

## Mission

Build the user-facing Telegram product: secure user onboarding, isolated
conversation routing, multilingual bot behavior, web research with citations,
and an in-Telegram Mini App that displays the user's memory graph.

This branch consumes the memory contracts defined below. It does not implement
the production memory database, embeddings, extraction, or style-learning
algorithms.

## Owned Files

You may create or modify:

```text
bot/**
web/**
api/main.py
api/deps.py
api/routes/**
zara/tools/web_search.py
zara/tools/browser.py
zara/tools/base.py
tests/telegram/**
tests/product_api/**
tests/research/**
docs/telegram-product/**
web/package.json
web/package-lock.json
web/vite.config.ts
requirements-telegram.txt
.env.telegram.example
```

## Files You Must Not Modify

```text
zara/tenancy/**
zara/intelligence/**
zara/storage/**
zara/memory/**
zara/retrieval/**
zara/core/learn.py
zara/core/profile.py
zara/llm/prompts.py
zara-vault/**
AGENT_1_MEMORY_PLATFORM.md
requirements.txt
.env.example
requirements-memory.txt
.env.memory.example
```

Do not reimplement memory extraction or vector search in this branch.

## Memory Contract

Define a protocol or adapter matching these methods. Use an in-memory fake in
tests until Agent 1's branch is merged.

```python
class UserContextService:
    def build_context(
        self,
        tenant_id: str,
        message: str,
        recent_messages: list[dict],
        token_budget: int = 4000,
    ) -> dict: ...

class MemoryService:
    def learn_exchange(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> dict: ...

    def list_memories(
        self,
        tenant_id: str,
        *,
        memory_type: str | None = None,
        limit: int = 100,
    ) -> list[dict]: ...

    def graph(
        self,
        tenant_id: str,
        *,
        limit: int = 300,
    ) -> dict: ...
```

Do not import Agent 1's concrete storage classes. Depend only on a protocol,
dependency injection boundary, or HTTP-compatible adapter.

## Functional Requirements

### Telegram Identity and Sessions

1. Use one public Telegram bot.
2. Treat Telegram user ID as the initial external identity.
3. Map each Telegram user to a stable internal `tenant_id`.
4. Never keep production conversation state only in process dictionaries.
5. Route concurrent messages sequentially per tenant.
6. Keep different tenants concurrent.
7. Support Uzbek, Russian, English, and mixed-language commands and UI text.

### Agent Turn

For every message:

1. Resolve authenticated tenant.
2. Load recent conversation state.
3. Call `UserContextService.build_context()`.
4. Decide whether current web research is required.
5. Run the model with profile, style, memory, and research context.
6. Return short Telegram-friendly message blocks.
7. Queue `MemoryService.learn_exchange()` after the response.

The bot must never claim it browsed or completed an action unless a tool result
confirms it.

### Web Research

Implement a controlled research service:

- Prefer search/fetch for ordinary research.
- Use browser automation only for dynamic pages that require it.
- Return title, URL, excerpt, and retrieval timestamp for every source.
- Put citations into the final response.
- Enforce request timeout, response-size limits, and blocked private-network
  addresses.
- Keep browser contexts isolated per tenant and short-lived.
- Do not support purchases, publishing, form submission, or login automation
  in this branch.

### Telegram Mini App

Turn the existing web graph into a Telegram Mini App:

- Validate Telegram `initData` on the backend.
- Never trust a tenant ID supplied directly by the browser.
- Add a bot menu or inline button labeled `Memory`.
- Fetch only the authenticated user's graph.
- Optimize the graph for mobile screens.
- Initially load no more than 300 nodes.
- Support search and type filters.
- Show node details.
- Support Uzbek, Russian, and English UI strings.
- Respect Telegram light/dark theme variables.

Memory editing can be represented in the API/UI, but use a fake adapter if the
real Agent 1 service is not available.

## Required Product API

Create or preserve endpoints equivalent to:

```text
POST /api/telegram/auth
POST /api/chat
GET  /api/me
GET  /api/memories
GET  /api/graph
POST /api/research
```

Authentication must derive the tenant from validated Telegram identity.

`GET /api/graph` must consume this shape:

```json
{
  "nodes": [
    {
      "id": "stable-id",
      "type": "person|project|preference|task|decision|event|fact",
      "label": "display name",
      "summary": "short description",
      "confidence": 0.9,
      "updated_at": "ISO-8601"
    }
  ],
  "edges": [
    {
      "id": "stable-id",
      "source": "node-id",
      "target": "node-id",
      "type": "related_to"
    }
  ]
}
```

## Security Tests

Add tests proving:

- Invalid Telegram `initData` is rejected.
- One Telegram user cannot request another tenant's graph or memories.
- Tenant ID query/body spoofing is ignored or rejected.
- Browser research blocks localhost and private-network targets.
- Concurrent messages from one tenant remain ordered.
- Different tenants do not share conversation history.

## Deliverables

- Telegram identity and tenant routing
- Durable session abstraction with a local test adapter
- Context-aware agent orchestration using the shared protocol
- Web research service with citations
- Telegram Mini App memory graph
- Uzbek/Russian/English UI strings
- Bot button that opens the Mini App
- Focused security and product tests
- `docs/telegram-product/README.md` explaining setup
- Additive `requirements-telegram.txt` and `.env.telegram.example` files; do
  not merge them into the root dependency/config files on this branch

## Acceptance Criteria

Run:

```bash
pytest tests/telegram tests/product_api tests/research
cd web && npm test --if-present && npm run build
```

All tests must pass without requiring Agent 1's branch. Use fakes at the
contract boundary.

The final branch report must include:

- Files changed
- API routes
- Telegram authentication approach
- Research safety controls
- Tests run
- Known limitations

## Explicit Non-Goals

- PostgreSQL memory schema
- pgvector retrieval
- Memory extraction algorithms
- Style-learning algorithms
- Cross-tenant storage implementation
- Google account integration
- Publishing Telegram channel posts
- Reservations, payments, or irreversible actions
- iMessage
