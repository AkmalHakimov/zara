# Zara - Personal AI Memory Service

Your private memory layer for OpenClaw. Zara stores raw logs locally, extracts
structured memories, builds an Obsidian-style graph, learns your writing style,
and retrieves relevant context. OpenClaw owns channels, service integrations,
tool execution, approvals, and the conversational model.

See [OPENCLAW.md](OPENCLAW.md) for trusted single-owner OpenClaw use.
See [PRODUCTION.md](PRODUCTION.md) for the multi-user Telegram deployment.

---

## Architecture

```
new input
  ↓ store raw log (raw/)
  ↓ classify importance (LLM)
  ↓ extract candidate memories (LLM)
  ↓ save .md notes to vault
  ↓ update vector index (ChromaDB)
  ↓ update keyword index (SQLite FTS5)
  ↓ graph expansion on retrieval
  ↓ context packing → OpenClaw agent
  ↓ (periodic) update profile/style
```

### Memory levels

| Level | Description |
|-------|-------------|
| **Raw log** | Original messages, notes, exports. Stored verbatim. Not trusted. |
| **Extracted** | Facts, tasks, decisions, people, projects. Structured `.md` notes with confidence scores. |
| **Trusted profile** | Stable long-term facts. Updated conservatively. |
| **Noise** | Trivial/temporary. Discarded. |

---

## Folder structure

```
zara/
├── .env                    # Your config (copy from .env.example)
├── requirements.txt
├── zara/
│   ├── cli.py              # CLI entry point
│   ├── mcp_server.py       # OpenClaw MCP memory bridge
│   ├── config.py           # All config from .env
│   ├── core/
│   │   ├── classify.py     # LLM-based importance classifier
│   │   ├── extract.py      # File extraction (md, txt, JSON/Telegram)
│   │   ├── ingest.py       # Full ingest pipeline
│   │   ├── pipeline.py     # Central pipeline object
│   │   └── profile.py      # Profile + style updates
│   ├── memory/
│   │   ├── models.py       # Pydantic data models
│   │   ├── vault.py        # Vault read/write/graph ops
│   │   ├── notes.py        # Note creation from memories
│   │   └── graph.py        # Wikilink graph expansion
│   ├── retrieval/
│   │   ├── embeddings.py   # OpenAI or local sentence-transformers
│   │   ├── vector_store.py # ChromaDB wrapper
│   │   ├── keyword.py      # SQLite FTS5 keyword search
│   │   ├── hybrid.py       # RRF hybrid ranking
│   │   └── context.py      # Token-budget context packing
│   ├── tools/              # Legacy direct integrations (off by default)
│   └── llm/
│       ├── client.py       # OpenAI / Anthropic wrapper
│       └── prompts.py      # All prompt templates
└── zara-vault/
    ├── raw/                # Raw logs (never auto-trusted)
    ├── daily/              # Daily notes
    ├── profile/            # Trusted profile files
    ├── people/             # Person notes
    ├── projects/           # Project notes
    ├── memories/           # Extracted memories
    │   ├── tasks/
    │   ├── decisions/
    │   ├── events/
    │   ├── facts/
    │   └── preferences/
    ├── style/              # Writing style evidence
    ├── indexes/
    └── audit/              # Audit log
```

---

## Install

```bash
cd zara
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                   # Install zara CLI
cp .env.example .env
# Edit .env: add OPENAI_API_KEY, set OWNER_NAME

# Start the MCP server directly (normally OpenClaw starts it)
python -m zara.mcp_server
```

---

## Commands

```bash
# Index / re-index the vault
zara index

# Ingest a file (Telegram export, markdown, txt)
zara ingest ./zara-vault/raw/telegram/example-export.json

# Extract memories from a file (dry-run, no vault writes)
zara extract ./some-notes.md

# Update trusted profile (all sections)
zara update-profile

# Update writing-style profile from evidence log
zara update-style

# Hybrid search
zara search "Zara memory architecture"

# Retrieve with graph expansion
zara retrieve "what did I decide about memory storage"

# Ask a question
zara ask "what are my current projects?"

# Chat (classify + store + answer in one command)
zara chat "I decided to name the project Zargar"

# Vault graph stats
zara graph

# Audit log
zara audit-log

# OpenClaw integration
openclaw mcp add zara-memory --command "$PWD/.venv/bin/python" --arg -m --arg zara.mcp_server
```

---

## Example outputs

### `zara extract example-export.json`

```
╭─ Memory 1 ─────────────────────────────────────────────╮
│ PROJECT  confidence=0.95                                │
│ Akmal is building a personal AI agent named Zara.       │
│ links=['Zara', 'Second Brain']  tags=['project', 'ai']  │
╰─────────────────────────────────────────────────────────╯
╭─ Memory 2 ─────────────────────────────────────────────╮
│ EVENT  confidence=0.85                                  │
│ Akmal has a meeting with Aziz tomorrow at 3pm.          │
│ links=['Aziz']  tags=['event', 'meeting']               │
╰─────────────────────────────────────────────────────────╯
╭─ Memory 3 ─────────────────────────────────────────────╮
│ DECISION  confidence=0.9                                │
│ Akmal decided to use ChromaDB for vector storage.       │
│ links=['ChromaDB', 'Zara']  tags=['decision', 'tech']   │
╰─────────────────────────────────────────────────────────╯
```

### `zara retrieve "what did I decide about memory storage"`

```
┌ Retrieve: 'what did I decide about memory storage' ──────────┐
│ #  Score  Source   Note                  Excerpt              │
│ 1  0.821  vector   use-markdown-vault    Akmal decided to...  │
│ 2  0.743  hybrid   Zara                  Stack: Python, Chr..  │
│ 3  0.612  graph    current-projects      Active: Zara – Per..  │
└──────────────────────────────────────────────────────────────┘
```

### `zara ask "what are my current projects?"`

```
╭─ Zara ──────────────────────────────────────────────────────╮
│ Based on your vault, your current active project is **Zara** │
│ – a personal AI second brain you're building with Python,    │
│ ChromaDB, SQLite FTS5, and an Obsidian-style markdown vault. │
│                                                              │
│ [source: current-projects.md] [source: Zara.md]             │
╰─────────────────────────────────────────────────────────────╯
```

### Calendar event flow

```
zara chat "Zara, schedule coffee with Aziz tomorrow at 3pm for one hour"

# Zara extracts intent: create_calendar_event
# Zara resolves Aziz from people/Aziz.md
# Zara shows preview:

Create calendar event?
  Title    : Coffee with Aziz
  Start    : Wednesday, January 16 2024 at 15:00
  End      : 16:00
  Duration : 60 min
  Person   : Aziz

Type 'y' to confirm.
> y
✓ Event created. Memory note saved. Audit log updated.
```

---

## Vector store comparison

| | ChromaDB | Qdrant local | SQLite-vec |
|---|---|---|---|
| Install | `pip install chromadb` | `pip install qdrant-client` | `pip install sqlite-vec` |
| Server required | No (embedded) | No (embedded mode) | No |
| Python API | Excellent | Excellent | Manual |
| Filtering | Basic metadata | Advanced payload | Limited |
| Scale | ~100k docs | Millions | ~50k practical |
| MVP simplicity | ★★★★★ | ★★★★☆ | ★★★☆☆ |

**Choice for MVP: ChromaDB** – pure Python, zero config, file-based.

---

## Writing style update flow

1. Every message is classified → `style_evidence` phrases extracted
2. Phrases appended to `style/evidence-log.md`
3. `zara update-style` uses accumulated evidence to update `profile/writing-style.md`
4. Profile updated conservatively (LLM must see repeated patterns)

---

## Tool access safety

- All tools read-only by default
- Write actions (`calendar_create`, etc.) return a `requires_confirmation=True` result
- User must type `y` explicitly
- All actions logged to `audit/audit-log.md`
- Secrets never stored in vault (only `.env` and `token.json`)
- Per-tool enable/disable via `zara tools enable/disable <name>`

---

## Testing

```bash
pip install pytest
pytest tests/ -v

# Run just pipeline tests (no API key needed, LLM is mocked)
pytest tests/test_pipeline.py -v

# Run vault tests
pytest tests/test_vault.py -v

# Run retrieval tests (mocks embeddings)
pytest tests/test_retrieval.py -v
```

### What the tests cover

| Test | What it checks |
|------|----------------|
| `test_classify_returns_result` | LLM response parsed into ClassificationResult |
| `test_noise_message_flagged` | Trivial messages marked as noise |
| `test_llm_failure_falls_back` | Graceful fallback on API error |
| `test_write_and_read_note` | Round-trip vault write + read |
| `test_wikilinks_extracted` | [[links]] parsed from content |
| `test_memory_saved_as_markdown` | ExtractedMemory → .md file |
| `test_upsert_and_search` | FTS5 keyword search works |
| `test_rrf_merge_deduplicates` | Hybrid deduplication |
| `test_token_budget_respected` | Context packing respects limit |
| `test_graph_expansion` | Wikilinks followed correctly |
| `test_backlink_index` | Backlinks built from vault |

---

## Next steps

1. **Telegram live sync** – poll Telegram via MTProto (Telethon) for real-time ingestion
2. **Gmail ingestion** – read emails, extract decisions/tasks
3. **GitHub integration** – track commits, PRs, issues as memories
4. **Periodic cron** – `zara update-profile` run nightly
5. **Web UI** – simple Flask/FastAPI chat interface
6. **Stale memory detection** – flag memories older than 90 days for review
7. **Conflict detection** – LLM checks if new memory contradicts existing trusted fact
8. **Fine-tuned style model** – once enough evidence, fine-tune a small model on writing style
