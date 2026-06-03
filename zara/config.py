"""Central configuration loaded from environment / .env."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── Paths ──────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent
VAULT_PATH = Path(os.getenv("VAULT_PATH", BASE_DIR / "zara-vault"))
CHROMA_PATH = Path(os.getenv("CHROMA_PATH", VAULT_PATH / ".chroma"))
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", VAULT_PATH / ".index.db"))

# ── Owner ──────────────────────────────────────────────────────────────────
OWNER_NAME: str = os.getenv("OWNER_NAME", "Akmal")

# ── LLM ───────────────────────────────────────────────────────────────────
LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai")
LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

# ── Embeddings ────────────────────────────────────────────────────────────
EMBEDDING_PROVIDER: str = os.getenv("EMBEDDING_PROVIDER", "openai")
EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# ── Retrieval ─────────────────────────────────────────────────────────────
RETRIEVAL_TOP_K: int = int(os.getenv("RETRIEVAL_TOP_K", "10"))
GRAPH_EXPANSION_DEPTH: int = int(os.getenv("GRAPH_EXPANSION_DEPTH", "1"))
GRAPH_EXPANSION_MAX: int = int(os.getenv("GRAPH_EXPANSION_MAX", "5"))
CONTEXT_TOKEN_BUDGET: int = int(os.getenv("CONTEXT_TOKEN_BUDGET", "4000"))

# ── Google ────────────────────────────────────────────────────────────────
GOOGLE_CREDENTIALS_PATH: str = os.getenv("GOOGLE_CREDENTIALS_PATH", "./credentials.json")
GOOGLE_TOKEN_PATH: str = os.getenv("GOOGLE_TOKEN_PATH", "./token.json")

# ── Vault folder names ────────────────────────────────────────────────────
RAW_DIR      = VAULT_PATH / "raw"
DAILY_DIR    = VAULT_PATH / "daily"
PROFILE_DIR  = VAULT_PATH / "profile"
PEOPLE_DIR   = VAULT_PATH / "people"
PROJECTS_DIR = VAULT_PATH / "projects"
MEMORIES_DIR = VAULT_PATH / "memories"
STYLE_DIR    = VAULT_PATH / "style"
INDEXES_DIR  = VAULT_PATH / "indexes"
AUDIT_DIR    = VAULT_PATH / "audit"
