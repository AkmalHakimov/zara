"""
The main memory decision pipeline.

Chat fast path:
  message → [concurrent: vector search + keyword search] → pack context
          → load profile (cached) → LLM answer → return

Background (after response sent):
  message → save raw log → classify (LLM) → extract memories
          → save notes → index only new notes

No full-vault indexing during chat.
"""
from __future__ import annotations
import logging
import time as _time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_EXCEPTION
from pathlib import Path
from typing import Optional, List

from zara.core.ingest import ingest_text, ingest_file
from zara.core.profile import append_style_evidence
from zara.memory.vault import init_vault

log = logging.getLogger(__name__)


# ── Simple TTL cache ────────────────────────────────────────────────────────

class _TTLCache:
    """Thread-safe TTL value cache."""
    def __init__(self, ttl: float = 300.0):
        self._v = None
        self._at = 0.0
        self._ttl = ttl

    def get(self):
        if _time.monotonic() - self._at < self._ttl:
            return self._v
        return None

    def set(self, v):
        self._v = v
        self._at = _time.monotonic()

    def invalidate(self):
        self._at = 0.0


# ── Pipeline ────────────────────────────────────────────────────────────────

class Pipeline:
    def __init__(self) -> None:
        self._retrieval_ready = False
        self._profile_cache = _TTLCache(ttl=300.0)   # 5 min
        self._style_cache   = _TTLCache(ttl=300.0)

    def _ensure_retrieval(self) -> None:
        if not self._retrieval_ready:
            from zara.retrieval.vector_store import VectorStore
            from zara.retrieval.keyword import KeywordIndex
            self._vs = VectorStore()
            self._ki = KeywordIndex()
            self._retrieval_ready = True

    # ── Profile / style (cached) ───────────────────────────────────────────

    def _get_profile_cached(self) -> str:
        cached = self._profile_cache.get()
        if cached is not None:
            return cached
        value = self._load_profile()
        self._profile_cache.set(value)
        return value

    def _get_style_cached(self) -> str:
        cached = self._style_cache.get()
        if cached is not None:
            return cached
        value = self._load_writing_style()
        self._style_cache.set(value)
        return value

    def _load_profile(self) -> str:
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

    # ── Retrieval ──────────────────────────────────────────────────────────

    def _build_context(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.35,
        token_budget: Optional[int] = None,
    ) -> tuple[str, list, dict]:
        """
        Retrieve relevant chunks with parallel vector+keyword search.
        Returns (context_str, sources, timings).
        """
        from zara import config as cfg
        from zara.retrieval.hybrid import _rrf_merge
        from zara.memory.graph import expand_graph
        from zara.memory.models import RetrievedChunk
        from zara.retrieval.context import pack_context

        budget = token_budget or cfg.CHAT_CONTEXT_TOKEN_BUDGET
        timings: dict = {}

        try:
            self._ensure_retrieval()
        except Exception as e:
            log.warning("retrieval init failed: %s", e)
            return "", [], {}

        try:
            # ── Parallel vector + keyword search ──
            t0 = _time.perf_counter()
            with ThreadPoolExecutor(max_workers=2) as pool:
                vec_fut = pool.submit(self._vs.query, query, top_k)
                kw_fut  = pool.submit(self._ki.search, query, top_k)
                vector_results  = vec_fut.result()
                keyword_results = kw_fut.result()
            timings["search_s"] = round(_time.perf_counter() - t0, 3)

            # ── RRF merge ──
            chunks = _rrf_merge(vector_results, keyword_results)[:top_k]

            # ── Graph expansion (light: depth=1, max=GRAPH_EXPANSION_MAX) ──
            t_graph = _time.perf_counter()
            if cfg.GRAPH_EXPANSION_MAX > 0 and chunks:
                seed_paths = [Path(c.note_path) for c in chunks if Path(c.note_path).exists()]
                expanded = expand_graph(
                    seed_paths,
                    depth=1,
                    max_nodes=cfg.GRAPH_EXPANSION_MAX,
                )
                for note in expanded:
                    chunks.append(RetrievedChunk(
                        note_path=str(note.path),
                        note_title=note.title,
                        content=note.content[:400],
                        score=0.3,
                        source="graph",
                        links=note.links,
                    ))
            timings["graph_s"] = round(_time.perf_counter() - t_graph, 3)

            # ── Filter + pack ──
            relevant = [c for c in chunks if c.score >= min_score]
            if not relevant:
                return "", [], timings

            packet = pack_context(relevant, query, token_budget=budget)
            ctx_parts = [
                f"[{c.note_title}] (score={c.score:.2f})\n{c.content}"
                for c in packet.chunks
            ]
            context_str = "\n\n---\n\n".join(ctx_parts)
            sources = [
                {"title": c.note_title, "path": c.note_path,
                 "score": round(c.score, 3), "source": c.source}
                for c in packet.chunks
            ]
            return context_str, sources, timings

        except Exception as e:
            log.warning("_build_context error: %s", e)
            return "", [], timings

    # ── Fast answer (critical path) ────────────────────────────────────────

    def fast_answer(
        self,
        message: str,
        owner: Optional[str] = None,
    ) -> dict:
        """
        Critical path: tool routing → retrieve context → LLM.
        No ingestion, no indexing. Returns in ~1–4s.
        """
        from zara import config as cfg
        from zara.llm import client as llm
        from zara.llm import prompts

        t_total = _time.perf_counter()
        owner_n = owner or cfg.OWNER_NAME

        # OpenClaw owns channels and service tools. Keep the old router only
        # for temporary compatibility during migration.
        tool_result = None
        if cfg.LEGACY_INTEGRATIONS_ENABLED:
            try:
                from zara.tools.router import route
                tool_result = route(message)
            except Exception as e:
                log.debug("tool router error: %s", e)

        if tool_result is not None:
            # Confirmation required (write action) — return immediately without LLM
            if tool_result.requires_confirmation:
                total_s = _time.perf_counter() - t_total
                log.info("tool routing: confirmation required (%.3fs)", total_s)
                return {
                    "answer":               tool_result.confirmation_prompt or "",
                    "sources":              [],
                    "requires_confirmation": True,
                    "action_id":            tool_result.action_id,
                    "action_summary":       tool_result.action_summary,
                    "tool_name":            tool_result.tool_name,
                    "timings":              {"total_s": round(total_s, 3)},
                }

            # Tool returned a pre-formatted answer — return immediately, skip LLM
            if tool_result.formatted and tool_result.success:
                total_s = _time.perf_counter() - t_total
                log.info("tool routing: formatted answer via %s (%.3fs)", tool_result.tool_name, total_s)
                return {
                    "answer":    tool_result.formatted,
                    "sources":   [],
                    "tool_name": tool_result.tool_name,
                    "timings":   {"total_s": round(total_s, 3)},
                }

            # Tool failed (not connected / error) — return the message directly
            if not tool_result.success:
                msg = tool_result.formatted or tool_result.error or "tool error"
                total_s = _time.perf_counter() - t_total
                return {
                    "answer":  msg,
                    "sources": [],
                    "timings": {"total_s": round(total_s, 3)},
                }

        # Tool returned context_for_llm — blend with memory retrieval below
        tool_context = tool_result.context_for_llm if tool_result else None

        # 1. Retrieve relevant context
        t0 = _time.perf_counter()
        context_str, sources, search_timings = self._build_context(message)
        t_retrieve = _time.perf_counter() - t0

        # Prepend tool context if present
        if tool_context:
            context_str = tool_context + ("\n\n---\n\n" + context_str if context_str else "")

        # 2. Load profile + style (from cache — near-zero cost after first call)
        profile_str = self._get_profile_cached()
        style_str   = self._get_style_cached()

        # 3. Build prompt + call LLM
        system = prompts.ZARA_SYSTEM.format(
            owner=owner_n,
            profile=profile_str,
            style=style_str or "(no style profile yet — use your best judgment)",
            context=context_str or "(nothing relevant in vault — answer from profile + general knowledge)",
        )

        t_llm = _time.perf_counter()
        try:
            answer = llm.chat(system, prompts.ZARA_USER.format(message=message))
        except Exception as e:
            err = str(e)
            if any(k in err.lower() for k in ("api_key", "apikey", "authentication", "unauthorized", "invalid_api_key")):
                answer = "⚠️ api key not configured. set OPENAI_API_KEY in your .env file."
            else:
                answer = f"⚠️ error: {err}"
        t_llm_s = _time.perf_counter() - t_llm

        total_s = _time.perf_counter() - t_total
        log.info(
            "chat timing: retrieve=%.2fs (vec+kw=%.2fs graph=%.2fs) llm=%.2fs total=%.2fs sources=%d",
            t_retrieve,
            search_timings.get("search_s", 0),
            search_timings.get("graph_s", 0),
            t_llm_s,
            total_s,
            len(sources),
        )

        return {
            "answer": answer,
            "sources": sources,
            "timings": {
                "retrieve_s": round(t_retrieve, 3),
                "llm_s": round(t_llm_s, 3),
                "total_s": round(total_s, 3),
                **search_timings,
            },
        }

    # ── Background learning (deferred, runs after response sent) ──────────

    def background_learn(
        self,
        message: str,
        source: str = "web",
        memory_status: str = "approved",
    ) -> None:
        """
        Slow path: classify → extract → save notes → index only the new notes.
        Runs in a background thread after the response is already sent.
        Never indexes the full vault.
        """
        t0 = _time.perf_counter()
        try:
            result = ingest_text(message, source=source, memory_status=memory_status)

            if result.get("style_evidence"):
                append_style_evidence(result["style_evidence"])

            # Index only the newly saved notes (targeted, not full vault)
            note_paths = result.get("note_paths", [])
            if note_paths:
                try:
                    self._ensure_retrieval()
                    from zara.memory.vault import read_note
                    for path_str in note_paths:
                        try:
                            note = read_note(Path(path_str))
                            self._vs.upsert_note(note)
                            self._ki.upsert_note(note)
                        except Exception as e:
                            log.debug("index note failed (%s): %s", path_str, e)
                except Exception as e:
                    log.warning("background index failed: %s", e)

            log.info(
                "background_learn: %.2fs notes_saved=%d memory_candidates=%d",
                _time.perf_counter() - t0,
                result.get("notes_saved", 0),
                len(result.get("memory_candidates", [])),
            )
        except Exception as e:
            log.error("background_learn error: %s", e)

    # ── Legacy chat() (used by CLI / bot — unchanged API) ─────────────────

    def chat(
        self,
        message: str,
        source: str = "web",
        save_memory: bool = True,
        memory_status: str = "approved",
        owner: Optional[str] = None,
    ) -> dict:
        """
        Sync chat for CLI/bot. Runs fast_answer + optional background_learn
        in the same thread (blocking). For API use fast_answer + BackgroundTasks.
        """
        init_vault()
        result = self.fast_answer(message, owner=owner)

        ingest_result: dict = {}
        if save_memory:
            self.background_learn(message, source=source, memory_status=memory_status)

        return {
            "answer": result["answer"],
            "sources": result["sources"],
            "memory_candidates": ingest_result.get("memory_candidates", []),
            "memories_extracted": ingest_result.get("notes_saved", 0),
        }

    def ask(self, question: str, owner: Optional[str] = None) -> str:
        """Retrieve context then ask the LLM. Used by CLI."""
        init_vault()
        result = self.fast_answer(question, owner=owner)
        return result["answer"]

    # ── Input processing ───────────────────────────────────────────────────

    def process_text(
        self,
        text: str,
        source: str = "chat",
        owner: Optional[str] = None,
        index: bool = True,
    ) -> dict:
        init_vault()
        result = ingest_text(text, source=source, owner=owner)
        if result.get("style_evidence"):
            append_style_evidence(result["style_evidence"])
        if index and result.get("notes_saved", 0) > 0:
            self._ensure_retrieval()
            self._index_specific(result.get("note_paths", []))
        return result

    def process_file(
        self,
        path: Path,
        owner: Optional[str] = None,
        index: bool = True,
    ) -> dict:
        init_vault()
        result = ingest_file(path, owner=owner)
        if index and result.get("notes_saved", 0) > 0:
            self._ensure_retrieval()
            self._index_specific(result.get("note_paths", []))
        return result

    # ── Indexing ───────────────────────────────────────────────────────────

    def index_vault(self) -> dict:
        """Re-index the entire vault. Called by `zara index`."""
        init_vault()
        self._ensure_retrieval()
        from zara.memory.vault import iter_notes
        indexed = 0
        for note in iter_notes():
            self._vs.upsert_note(note)
            self._ki.upsert_note(note)
            indexed += 1
        return {"vector_indexed": indexed, "keyword_indexed": indexed}

    def _index_specific(self, paths: List[str]) -> None:
        """Index only the given note paths."""
        from zara.memory.vault import read_note
        for path_str in paths:
            try:
                note = read_note(Path(path_str))
                self._vs.upsert_note(note)
                self._ki.upsert_note(note)
            except Exception:
                pass

    def _index_recent(self, limit: int = 20) -> None:
        """Index the most recently modified notes. Used by worker."""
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

    # ── Search API ─────────────────────────────────────────────────────────

    def search(self, query: str, top_k: Optional[int] = None) -> List[dict]:
        self._ensure_retrieval()
        from zara.retrieval.hybrid import HybridRetriever
        retriever = HybridRetriever(self._vs, self._ki)
        chunks = retriever.retrieve(query, top_k=top_k)
        return [c.model_dump() for c in chunks]

    def retrieve(self, query: str, top_k: Optional[int] = None) -> List[dict]:
        self._ensure_retrieval()
        from zara import config
        from zara.retrieval.hybrid import HybridRetriever
        from zara.memory.graph import expand_graph
        from zara.memory.models import RetrievedChunk

        retriever = HybridRetriever(self._vs, self._ki)
        chunks = retriever.retrieve(query, top_k=top_k)
        seed_paths = [Path(c.note_path) for c in chunks if Path(c.note_path).exists()]
        expanded = expand_graph(seed_paths, depth=config.GRAPH_EXPANSION_DEPTH, max_nodes=config.GRAPH_EXPANSION_MAX)
        for note in expanded:
            chunks.append(RetrievedChunk(
                note_path=str(note.path),
                note_title=note.title,
                content=note.content[:600],
                score=0.3,
                source="graph",
                links=note.links,
            ))
        return [c.model_dump() for c in chunks]


# ── Module-level singleton ──────────────────────────────────────────────────

_pipeline: Optional[Pipeline] = None

def get_pipeline() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = Pipeline()
    return _pipeline
