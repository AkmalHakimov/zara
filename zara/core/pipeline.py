"""
The main memory decision pipeline.

new input
  → store raw
  → classify importance
  → extract candidate memories
  → save extracted markdown notes
  → update vector + FTS indexes
  → (periodic) update profile/style
"""
from __future__ import annotations
from pathlib import Path
from typing import Optional, List

from zara.core.ingest import ingest_text, ingest_file
from zara.core.profile import append_style_evidence
from zara.memory.vault import init_vault


class Pipeline:
    """
    Central pipeline object. Keeps retrieval layer lazy-loaded so you can
    run classify/extract without needing embeddings set up.
    """

    def __init__(self) -> None:
        self._retrieval_ready = False

    def _ensure_retrieval(self) -> None:
        if not self._retrieval_ready:
            from zara.retrieval.vector_store import VectorStore
            from zara.retrieval.keyword import KeywordIndex
            self._vs = VectorStore()
            self._ki = KeywordIndex()
            self._retrieval_ready = True

    # ── Input processing ───────────────────────────────────────────────────

    def process_text(
        self,
        text: str,
        source: str = "chat",
        owner: Optional[str] = None,
        index: bool = True,
    ) -> dict:
        """
        Full pipeline for a single text input.
        Returns summary dict.
        """
        init_vault()
        result = ingest_text(text, source=source, owner=owner)

        # Stash style evidence without triggering full update
        if result.get("style_evidence"):
            append_style_evidence(result["style_evidence"])

        # Index newly created notes
        if index and result.get("notes_saved", 0) > 0:
            self._ensure_retrieval()
            self._index_recent()

        return result

    def process_file(
        self,
        path: Path,
        owner: Optional[str] = None,
        index: bool = True,
    ) -> dict:
        """Full pipeline for a file."""
        init_vault()
        result = ingest_file(path, owner=owner)

        if index and result.get("notes_saved", 0) > 0:
            self._ensure_retrieval()
            self._index_recent()

        return result

    # ── Indexing ───────────────────────────────────────────────────────────

    def index_vault(self) -> dict:
        """Re-index the entire vault. Called by `zara index`."""
        init_vault()
        self._ensure_retrieval()

        from zara.memory.vault import iter_notes
        indexed_v = 0
        indexed_k = 0
        for note in iter_notes():
            self._vs.upsert_note(note)
            self._ki.upsert_note(note)
            indexed_v += 1
            indexed_k += 1

        return {"vector_indexed": indexed_v, "keyword_indexed": indexed_k}

    def _index_recent(self, limit: int = 20) -> None:
        """Index the most recently modified notes (quick update)."""
        from zara.memory.vault import list_note_paths, read_note
        paths = list_note_paths()
        paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
        for p in paths:
            try:
                note = read_note(p)
                self._vs.upsert_note(note)
                self._ki.upsert_note(note)
            except Exception:
                pass

    # ── Retrieval + answer ─────────────────────────────────────────────────

    def search(self, query: str, top_k: Optional[int] = None) -> List[dict]:
        """Hybrid search, returns list of result dicts."""
        self._ensure_retrieval()
        from zara.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(self._vs, self._ki)
        chunks = retriever.retrieve(query, top_k=top_k)
        return [c.model_dump() for c in chunks]

    def retrieve(self, query: str, top_k: Optional[int] = None) -> List[dict]:
        """Like search but also applies graph expansion."""
        self._ensure_retrieval()
        from zara import config
        from zara.retrieval.hybrid import HybridRetriever
        from zara.memory.graph import expand_graph
        from zara.memory.vault import resolve_wikilink, read_note
        from pathlib import Path

        retriever = HybridRetriever(self._vs, self._ki)
        chunks    = retriever.retrieve(query, top_k=top_k)

        # Graph expansion
        seed_paths = []
        for c in chunks:
            p = Path(c.note_path)
            if p.exists():
                seed_paths.append(p)

        expanded = expand_graph(
            seed_paths,
            depth=config.GRAPH_EXPANSION_DEPTH,
            max_nodes=config.GRAPH_EXPANSION_MAX,
        )
        from zara.memory.models import RetrievedChunk
        for note in expanded:
            chunks.append(RetrievedChunk(
                note_path=note.path,
                note_title=note.title,
                content=note.content[:600],
                score=0.3,
                source="graph",
                links=note.links,
            ))

        return [c.model_dump() for c in chunks]

    def _load_profile(self) -> str:
        """
        Load all profile sections into a single compact string.
        Always injected into the system prompt — never gated on retrieval.
        """
        from zara import config as cfg
        import frontmatter as fm_lib

        sections = ["about-me", "preferences", "current-projects", "goals"]
        parts = []
        for name in sections:
            path = cfg.PROFILE_DIR / f"{name}.md"
            if not path.exists():
                continue
            try:
                post = fm_lib.loads(path.read_text(encoding="utf-8"))
                body = post.content.strip()
                if body:
                    parts.append(f"### {name}\n{body}")
            except Exception:
                pass

        return "\n\n".join(parts) if parts else "(profile not seeded yet)"

    def _load_writing_style(self) -> str:
        """Load writing-style profile content, empty string if missing."""
        from zara import config as cfg
        import frontmatter as fm_lib
        try:
            path = cfg.PROFILE_DIR / "writing-style.md"
            if path.exists():
                post = fm_lib.loads(path.read_text(encoding="utf-8"))
                return post.content.strip()
        except Exception:
            pass
        return ""

    def _build_context(self, query: str, top_k: int = 8, min_score: float = 0.35) -> tuple:
        """
        Retrieve relevant chunks for a query.
        Returns (context_str, sources_list).
        Only includes chunks with score >= min_score so irrelevant memory is not injected.
        """
        from zara import config as cfg
        from zara.retrieval.hybrid import HybridRetriever
        from zara.memory.graph import expand_graph
        from zara.memory.models import RetrievedChunk
        from zara.retrieval.context import pack_context
        from pathlib import Path

        try:
            self._ensure_retrieval()
        except Exception:
            return "", []

        try:
            retriever = HybridRetriever(self._vs, self._ki)
            chunks = retriever.retrieve(query, top_k=top_k)

            seed_paths = [Path(c.note_path) for c in chunks if Path(c.note_path).exists()]
            expanded = expand_graph(
                seed_paths,
                depth=cfg.GRAPH_EXPANSION_DEPTH,
                max_nodes=cfg.GRAPH_EXPANSION_MAX,
            )
            for note in expanded:
                chunks.append(RetrievedChunk(
                    note_path=str(note.path),
                    note_title=note.title,
                    content=note.content[:600],
                    score=0.3,
                    source="graph",
                    links=note.links,
                ))

            # Filter to relevant chunks only
            relevant = [c for c in chunks if c.score >= min_score]
            if not relevant:
                return "", []

            packet = pack_context(relevant, query)
            ctx_parts = []
            for c in packet.chunks:
                ctx_parts.append(f"[{c.note_title}] (score={c.score:.2f})\n{c.content}")
            context_str = "\n\n---\n\n".join(ctx_parts)

            sources = [
                {
                    "title": c.note_title,
                    "path": c.note_path,
                    "score": round(c.score, 3),
                    "source": c.source,
                }
                for c in packet.chunks
            ]
            return context_str, sources
        except Exception:
            return "", []

    def chat(
        self,
        message: str,
        source: str = "web",
        save_memory: bool = True,
        memory_status: str = "approved",
        owner: Optional[str] = None,
    ) -> dict:
        """
        Smart chat: ingest → retrieve relevant context → answer naturally.
        Returns {answer, sources, memory_candidates, memories_extracted}.
        Never crashes on retrieval/indexing errors.
        """
        from zara import config as cfg
        from zara.llm import client as llm
        from zara.llm import prompts

        init_vault()
        owner_n = owner or cfg.OWNER_NAME

        # 1. Ingest into memory (non-blocking – errors don't kill the response)
        ingest_result: dict = {}
        if save_memory:
            try:
                ingest_result = ingest_text(
                    message,
                    source=source,
                    memory_status=memory_status,
                )
                if ingest_result.get("style_evidence"):
                    from zara.core.profile import append_style_evidence
                    append_style_evidence(ingest_result["style_evidence"])
            except Exception:
                pass

        # 2. Retrieve relevant context
        context_str, sources = self._build_context(message)

        # 3. Always load profile + style (never gated on retrieval)
        profile_str = self._load_profile()
        style_str = self._load_writing_style()

        # 4. Call LLM
        system = prompts.ZARA_SYSTEM.format(
            owner=owner_n,
            profile=profile_str,
            style=style_str or "(no style profile yet — use your best judgment)",
            context=context_str or "(nothing relevant in vault — answer from profile + general knowledge)",
        )
        try:
            answer = llm.chat(system, prompts.ZARA_USER.format(message=message))
        except Exception as e:
            err = str(e)
            if any(k in err.lower() for k in ("api_key", "apikey", "authentication", "unauthorized", "invalid_api_key")):
                answer = "⚠️ api key not configured. set OPENAI_API_KEY in your .env file."
            else:
                answer = f"⚠️ error calling llm: {err}"

        return {
            "answer": answer,
            "sources": sources,
            "memory_candidates": ingest_result.get("memory_candidates", []),
            "memories_extracted": ingest_result.get("notes_saved", 0),
        }

    def ask(self, question: str, owner: Optional[str] = None) -> str:
        """Retrieve context then ask the LLM. Used by CLI."""
        result = self.chat(question, source="cli", save_memory=False, owner=owner)
        return result["answer"]


# ── Module-level singleton ─────────────────────────────────────────────────

_pipeline: Optional[Pipeline] = None

def get_pipeline() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = Pipeline()
    return _pipeline
