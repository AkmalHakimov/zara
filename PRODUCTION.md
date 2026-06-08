# Production Deployment

The multi-user Telegram product uses PostgreSQL. The original OpenClaw vault
remains available as a separate trusted single-owner mode.

## Start

```bash
cp .env.production.example .env.production
# Fill secrets and replace example domains/passwords.
docker compose up --build -d
```

The composition runs PostgreSQL, FastAPI, one Telegram polling bot, and Nginx
serving the Mini App.

The container uses `requirements-product.txt`, which intentionally excludes
legacy ChromaDB and local transformer dependencies.

## Required Configuration

- `TELEGRAM_BOT_TOKEN`: token from BotFather.
- `AUTH_TOKEN_SECRET`: independent random signing secret.
- `OPENAI_API_KEY`: model and memory extraction API key.
- `MEMORY_DATABASE_URL`: PostgreSQL URL for memory and tenant data.
- `SESSION_DATABASE_URL`: PostgreSQL URL for conversation and action state.
- `POSTGRES_PASSWORD`: must match the password in both database URLs.
- `MINI_APP_URL`: public HTTPS URL exposed by the web service.
- `CORS_ORIGINS`: comma-separated allowed browser origins.

The database schema is applied at startup when `MEMORY_AUTO_MIGRATE=true`.
For controlled deployments, apply `zara/storage/postgres_schema.sql` through
your migration system and set this value to `false`.

## Scaling

- API replicas may scale horizontally. PostgreSQL advisory locks serialize
  turns for the same tenant across workers.
- Keep the polling bot at one replica. Move to Telegram webhooks before scaling
  the bot horizontally.
- Account for every API and bot process when setting the PostgreSQL pool size.
- Back up PostgreSQL; it contains memory, graph, style, sessions, and pending
  actions.

## Security

Keep `LEGACY_INTEGRATIONS_ENABLED=false` in a multi-user deployment. The legacy
Gmail, Calendar, and iMessage implementations use machine-wide credentials and
are intentionally excluded from tenant agents. Replace them with per-tenant
OAuth connections before exposing those tools.

OpenClaw should remain a trusted single-owner runtime. Do not share one
OpenClaw credential boundary across unrelated tenants.
