# Agent 1 Brief: Multi-Tenant Memory and Language Intelligence

## Branch

Use branch:

```text
feature/multitenant-memory
```

Start from the same clean base commit used by Agent 2. Do not merge Agent 2's
branch while implementing this brief.

## Mission

Build the tenant-aware intelligence foundation for Zara. The result must let
many users have completely separate profiles, memories, graph relationships,
language preferences, writing styles, and retrieval context.

This branch does not own Telegram, the Mini App, browser automation, or web
research.

## Owned Files

You may create or modify:

```text
zara/tenancy/**
zara/intelligence/**
zara/storage/**
zara/memory/**
zara/retrieval/**
zara/core/learn.py
zara/core/profile.py
zara/llm/prompts.py
tests/tenant/**
tests/intelligence/**
docs/memory-platform/**
requirements-memory.txt
.env.memory.example
```

If an existing owned module is too coupled to the single-user vault, prefer
adding a new interface and adapter instead of rewriting unrelated behavior.

## Files You Must Not Modify

```text
bot/**
web/**
api/main.py
api/routes/**
zara/tools/**
zara/core/agent.py
zara/mcp_server.py
OPENCLAW.md
AGENT_2_TELEGRAM_PRODUCT.md
requirements.txt
.env.example
requirements-telegram.txt
.env.telegram.example
```

Do not edit generated vault content under `zara-vault/`.

## Required Interfaces

Expose these Python interfaces. Names can vary slightly, but behavior and data
shape must remain stable because Agent 2 will integrate against them.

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

class LanguageStyleService:
    def analyze_message(self, tenant_id: str, text: str) -> dict: ...
    def get_response_guidance(self, tenant_id: str, text: str) -> dict: ...
```

`build_context()` must return:

```json
{
  "profile": "compact stable user profile",
  "style": "response style instructions",
  "language": {
    "message_language": "uz|ru|en|mixed",
    "preferred_language": "uz|ru|en|adaptive",
    "script": "latin|cyrillic|mixed"
  },
  "conversation_summary": "compact summary",
  "memories": [],
  "context_text": "model-ready context",
  "sources": []
}
```

`graph()` must return:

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

Every storage and retrieval operation must require `tenant_id`. There must be
no implicit global owner in the new interfaces.

## Functional Requirements

1. Introduce a storage abstraction suitable for PostgreSQL plus pgvector.
2. Keep a local development adapter so tests do not require PostgreSQL.
3. Store original multilingual text without translating it destructively.
4. Detect Uzbek Latin, Uzbek Cyrillic, Russian, English, and mixed messages.
5. Learn stable style traits conservatively:
   - preferred language and script
   - formality
   - message length
   - paragraph and list preference
   - vocabulary and code-switching
6. Extract typed memories with:
   - tenant ID
   - source
   - confidence
   - original evidence
   - timestamps
   - status
7. Deduplicate semantically similar memories.
8. Retrieve relevant memories using tenant-filtered semantic and keyword
   search.
9. Build compact context packets rather than returning the complete history.
10. Produce graph nodes and edges suitable for a mobile visualization.

## Isolation Requirements

Add tests proving:

- Tenant A cannot retrieve Tenant B memories.
- Identical note titles remain separate across tenants.
- Style profiles remain separate.
- Graph responses contain only the requested tenant.
- Every public repository/service method rejects a missing tenant ID.

## Compatibility

Do not delete the current Markdown/Chroma implementation. Treat it as a
single-user legacy adapter or export source.

The new service layer must be usable without OpenClaw. OpenClaw integration is
an adapter concern, not the source of truth for memory.

## Deliverables

- Tenant-aware domain models and repository interfaces
- Local test adapter
- PostgreSQL/pgvector schema or migrations
- Multilingual language/style analyzer
- Tenant-filtered context builder
- Memory graph projection
- Focused unit and isolation tests
- `docs/memory-platform/README.md` explaining setup and contracts
- Additive `requirements-memory.txt` and `.env.memory.example` files; do not
  merge them into the root dependency/config files on this branch

## Acceptance Criteria

Run:

```bash
pytest tests/tenant tests/intelligence
```

All tests must pass without network access.

The final branch report must include:

- Files changed
- Database schema decisions
- Public interfaces
- Tests run
- Known limitations

## Explicit Non-Goals

- Telegram handlers
- Telegram authentication
- Mini App UI
- Browser automation
- Web search
- Publishing posts
- Reservations or external actions
- OpenClaw gateway deployment
