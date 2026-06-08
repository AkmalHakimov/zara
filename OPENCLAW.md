# OpenClaw Integration

OpenClaw owns the agent runtime, model selection, messaging channels, service
integrations, sessions, and action approvals. Zara remains the local memory
service.

## Architecture

```text
Telegram / WhatsApp / web / other channel
                  |
            OpenClaw Gateway
          OpenAI model + tools
                  |
          Zara MCP memory server
                  |
     Markdown vault + ChromaDB + FTS5
```

This avoids maintaining separate Telegram, Gmail, Calendar, Drive, Contacts,
and iMessage implementations inside Zara.

## 1. Install Zara

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

Set `OPENAI_API_KEY` in `.env`. Zara uses it for memory extraction and
embeddings. Keep `LEGACY_INTEGRATIONS_ENABLED=false`.

## 2. Install OpenClaw

OpenClaw requires Node 22.19+ and recommends Node 24:

```bash
curl -fsSL https://openclaw.ai/install.sh | bash
openclaw doctor
```

During onboarding, choose OpenAI and provide an OpenAI API key. A local model,
MiniMax subscription, or Mac mini is not required.

## 3. Register Zara's MCP server

Run this from the Zara repository:

```bash
openclaw mcp add zara-memory \
  --command "$PWD/.venv/bin/python" \
  --arg -m \
  --arg zara.mcp_server

openclaw mcp doctor zara-memory --probe
openclaw mcp tools zara-memory
```

The server exposes:

- `search_memory`
- `get_memory_context`
- `get_owner_profile`
- `remember`
- `read_memory`
- `list_recent_memories`

Use OpenClaw's channel setup for Telegram, WhatsApp, Discord, or other
messaging services. Configure Gmail, Calendar, and other actions in OpenClaw,
not in Zara.

## Security

- Revoke the Google OAuth client and token previously stored in
  `credentials.json` and `token.json`.
- Do not expose the OpenClaw Gateway publicly without authentication,
  firewall rules, and sandboxing.
- Keep write actions behind OpenClaw approval policies.
