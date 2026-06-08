# Memory Platform — Setup and Contracts

Multi-tenant memory and language intelligence for Zara.

## Packages

| Package | Purpose |
|---|---|
| `zara/tenancy/` | Tenant validation and domain model |
| `zara/storage/` | Repository protocols + SQLite/PostgreSQL/legacy adapters |
| `zara/intelligence/` | Language detection, style accumulation |
| `zara/memory/services.py` | `MemoryService`, `UserContextService` |
| `zara/memory/factory.py` | Public local service composition factory |
| `zara/retrieval/tenant_retriever.py` | Tenant-filtered retrieval wrapper |

## Quick start (local / tests)

```python
from zara.memory.factory import create_sqlite_memory_platform

platform = create_sqlite_memory_platform(":memory:")  # or a file path
tenant = platform.tenants.resolve_or_create(
    "telegram",
    "123456789",
    display_name="Telegram User",
)

# Learn from an exchange
platform.memory.learn_exchange(
    tenant_id=tenant.tenant_id,
    user_message="I want to build a mobile app in Flutter",
    assistant_message="Great choice! Flutter is cross-platform.",
    source="telegram",
)

# Build context for next message
ctx = platform.context.build_context(
    tenant_id=tenant.tenant_id,
    message="What framework should I use?",
    recent_messages=[],
)
print(ctx["context_text"])
platform.close()
```

## Public service contracts

### TenantService

```python
class TenantService:
    def resolve_or_create(
        self,
        external_provider: str,
        external_id: str,
        *,
        display_name: str = "",
        metadata: dict | None = None,
    ) -> TenantRecord: ...
```

Call this only after Telegram identity validation. Pass `"telegram"` and the
validated Telegram user ID. Never pass a tenant ID supplied by the client.

### MemoryService

```python
class MemoryService:
    def learn_exchange(
        self,
        tenant_id: str,
        user_message: str,
        assistant_message: str,
        source: str,
    ) -> dict: ...
    # Returns: {"entities": int, "user_facts": int, "tasks": int, "events": int}

    def list_memories(
        self,
        tenant_id: str,
        *,
        memory_type: str | None = None,
        limit: int = 100,
    ) -> list[dict]: ...

    def search_memories(
        self,
        tenant_id: str,
        query: str,
        *,
        limit: int = 20,
    ) -> list[dict]: ...

    def graph(
        self,
        tenant_id: str,
        *,
        limit: int = 300,
    ) -> dict: ...
    # Returns: {"nodes": [...], "edges": [...]}
```

### UserContextService

```python
class UserContextService:
    def build_context(
        self,
        tenant_id: str,
        message: str,
        recent_messages: list[dict],
        token_budget: int = 4000,
    ) -> dict: ...
    # Returns:
    # {
    #   "profile": str,
    #   "style": str,
    #   "language": {"message_language", "preferred_language", "script"},
    #   "conversation_summary": str,
    #   "memories": list[dict],
    #   "context_text": str,
    #   "sources": list[str],
    # }
```

### LanguageStyleService

```python
class LanguageStyleService:
    def analyze_message(self, tenant_id: str, text: str) -> dict: ...
    # Returns: {"message_language", "preferred_language", "script", "confidence"}

    def get_response_guidance(self, tenant_id: str, text: str) -> dict: ...
    # Returns: {"language": dict, "formality", "length_hint", "use_lists", "use_markdown"}

    def observe_message(self, tenant_id: str, text: str) -> StyleProfile: ...
    # Accumulates style traits; call after each user message
```

## Graph shape

```json
{
  "nodes": [
    {
      "id": "stable-uuid",
      "type": "person|project|preference|task|decision|event|fact",
      "label": "display name",
      "summary": "short description",
      "confidence": 0.9,
      "updated_at": "2024-01-01T00:00:00"
    }
  ],
  "edges": [
    {
      "id": "stable-uuid",
      "source": "node-id",
      "target": "node-id",
      "type": "related_to"
    }
  ]
}
```

## PostgreSQL schema

The canonical production schema is
`zara/storage/postgres_schema.sql`. It is applied automatically when
`MEMORY_AUTO_MIGRATE=true`.

Configure:

```dotenv
MEMORY_BACKEND=postgres
MEMORY_DATABASE_URL=postgresql://user:password@host:5432/zara
SESSION_BACKEND=postgres
SESSION_DATABASE_URL=postgresql://user:password@host:5432/zara
```

PostgreSQL uses pooled connections, tenant foreign keys, JSONB conversation
history, GIN full-text search with the multilingual `simple` dictionary, and
advisory locks to serialize a tenant across processes.

## Tenant isolation guarantees

1. Every memory, style, and graph read/delete query filters by `tenant_id`.
2. `validate_tenant_id()` raises `ValueError` before any query runs.
3. Deletion operations are scoped to the tenant.
4. The `LegacyVaultAdapter` only accepts `tenant_id="legacy"` and returns empty
   for all other tenants.
5. Tests in `tests/tenant/test_isolation.py` prove all isolation properties.

## Language detection

Supported languages: `uz` (Uzbek Latin), `uz` (Uzbek Cyrillic — same code, `script="cyrillic"`), `ru` (Russian), `en` (English), `mixed`.

Detection is pure-Python (no ML library) using:
- Unicode block membership (Latin vs Cyrillic)
- Uzbek exclusive Cyrillic characters: ў қ ғ ҳ
- Russian exclusive characters: ъ ё щ э ю я
- Uzbek Latin word-list hints
- Uzbek apostrophe patterns (o' g')

## Integration instructions for Agent 2

Agent 2 should depend on these four classes via dependency injection:
- `TenantService`
- `MemoryService`
- `UserContextService`
- `LanguageStyleService`

Do **not** import concrete storage adapters (`SQLiteMemoryRepository`, etc.)
from Agent 2 code. Use the public local factory in `api/deps.py`, then inject
the returned services.

Example integration in a FastAPI route:

```python
from zara.memory.factory import create_sqlite_memory_platform

platform = create_sqlite_memory_platform("./zara-memory.db")

get_tenant_service = lambda: platform.tenants
get_memory_service = lambda: platform.memory
get_context_service = lambda: platform.context
get_language_style_service = lambda: platform.language_style
```

## Running tests

```bash
pytest tests/tenant tests/intelligence -v
```

All tests run offline — no network access, no PostgreSQL required.
