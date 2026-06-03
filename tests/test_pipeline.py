"""
Tests for the memory decision pipeline.
Run: pytest tests/ -v

Most tests mock the LLM to avoid API calls.
"""
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_vault(tmp_path, monkeypatch):
    """Point vault to a temp directory for each test."""
    monkeypatch.setenv("VAULT_PATH",  str(tmp_path / "vault"))
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "index.db"))
    import importlib, zara.config as cfg
    importlib.reload(cfg)
    # Patch all path constants
    cfg.VAULT_PATH   = tmp_path / "vault"
    cfg.CHROMA_PATH  = tmp_path / "chroma"
    cfg.SQLITE_PATH  = tmp_path / "index.db"
    cfg.RAW_DIR      = cfg.VAULT_PATH / "raw"
    cfg.DAILY_DIR    = cfg.VAULT_PATH / "daily"
    cfg.PROFILE_DIR  = cfg.VAULT_PATH / "profile"
    cfg.PEOPLE_DIR   = cfg.VAULT_PATH / "people"
    cfg.PROJECTS_DIR = cfg.VAULT_PATH / "projects"
    cfg.MEMORIES_DIR = cfg.VAULT_PATH / "memories"
    cfg.STYLE_DIR    = cfg.VAULT_PATH / "style"
    cfg.INDEXES_DIR  = cfg.VAULT_PATH / "indexes"
    cfg.AUDIT_DIR    = cfg.VAULT_PATH / "audit"
    from zara.memory.vault import init_vault
    init_vault()
    return tmp_path


SAMPLE_CLASSIFICATION = {
    "should_store_raw": True,
    "should_extract_memory": True,
    "trusted_profile_update": False,
    "is_noise": False,
    "importance_score": 0.9,
    "memories": [
        {
            "type": "project",
            "text": "Akmal is building a personal AI agent named Zara.",
            "confidence": 0.95,
            "links": ["Zara", "Second Brain"],
            "tags": ["project", "ai"],
            "context_snippet": "well i wanna create this bot for myself",
        }
    ],
    "style_evidence": ["well i wanna", "give all access"],
}


# ── classify() ────────────────────────────────────────────────────────────

class TestClassify:
    def test_returns_classification_result(self, tmp_vault):
        with patch("zara.llm.client.chat", return_value=json.dumps(SAMPLE_CLASSIFICATION)):
            from zara.core.classify import classify
            result = classify("well i wanna create this bot for myself, naming it zara")

        assert result.should_store_raw is True
        assert result.should_extract_memory is True
        assert result.is_noise is False
        assert len(result.memories) == 1
        assert result.memories[0].type.value == "project"
        assert result.memories[0].confidence == 0.95

    def test_noise_message_flagged(self, tmp_vault):
        noise_resp = {**SAMPLE_CLASSIFICATION, "is_noise": True, "memories": [], "importance_score": 0.05}
        with patch("zara.llm.client.chat", return_value=json.dumps(noise_resp)):
            from zara.core.classify import classify
            result = classify("ok")
        assert result.is_noise is True
        assert len(result.memories) == 0

    def test_llm_failure_falls_back_safely(self, tmp_vault):
        with patch("zara.llm.client.chat", side_effect=Exception("API error")):
            from zara.core.classify import classify
            result = classify("some text")
        assert result.should_store_raw is True
        assert result.should_extract_memory is False


# ── vault operations ───────────────────────────────────────────────────────

class TestVault:
    def test_write_and_read_note(self, tmp_vault):
        from zara.memory.vault import write_note, read_note
        import zara.config as cfg
        path = cfg.MEMORIES_DIR / "facts" / "test-fact.md"
        write_note(path, "This is a test fact about [[Akmal]].", {
            "title": "Test Fact",
            "tags": ["test"],
            "confidence": 0.8,
        })
        note = read_note(path)
        assert note.title == "Test Fact"
        assert "Akmal" in note.links
        assert "test" in note.tags

    def test_iter_notes_finds_written_notes(self, tmp_vault):
        from zara.memory.vault import write_note, list_note_paths
        import zara.config as cfg
        for i in range(3):
            write_note(cfg.MEMORIES_DIR / "facts" / f"fact-{i}.md", f"Fact {i}", {"title": f"Fact {i}"})
        paths = list_note_paths(cfg.MEMORIES_DIR)
        assert len(paths) == 3

    def test_wikilinks_extracted(self, tmp_vault):
        from zara.memory.vault import write_note, read_note
        import zara.config as cfg
        path = cfg.PEOPLE_DIR / "TestPerson.md"
        write_note(path, "This person knows [[Akmal]] and [[Aziz]].", {"title": "TestPerson"})
        note = read_note(path)
        assert "Akmal" in note.links
        assert "Aziz" in note.links


# ── memory_to_note() ──────────────────────────────────────────────────────

class TestNotes:
    def test_memory_saved_as_markdown(self, tmp_vault):
        from zara.memory.models import ExtractedMemory, MemoryType
        from zara.memory.notes import memory_to_note
        from zara.memory.vault import read_note

        mem = ExtractedMemory(
            type=MemoryType.FACT,
            text="Akmal prefers Python over JavaScript.",
            confidence=0.85,
            links=["Akmal"],
            tags=["preference", "tech"],
            source="test",
            timestamp=datetime(2024, 1, 1),
        )
        path = memory_to_note(mem)
        assert path is not None
        assert path.exists()
        note = read_note(path)
        assert "Akmal" in note.links
        assert note.frontmatter["confidence"] == 0.85

    def test_raw_log_saved(self, tmp_vault):
        from zara.memory.notes import save_raw_log
        import zara.config as cfg
        path = save_raw_log("hello this is a test message", source="test")
        assert path.exists()
        assert "hello" in path.read_text()


# ── keyword index ──────────────────────────────────────────────────────────

class TestKeywordIndex:
    def test_upsert_and_search(self, tmp_vault):
        from zara.retrieval.keyword import KeywordIndex
        from zara.memory.models import VaultNote

        ki = KeywordIndex()
        note = VaultNote(
            path="/fake/note.md",
            title="Zara Project",
            content="Akmal is building Zara as a personal AI second brain memory agent.",
            tags=["project"],
            links=["Akmal", "Zara"],
        )
        ki.upsert_note(note)
        results = ki.search("personal AI memory")
        assert len(results) > 0
        assert "Zara Project" in [r.note_title for r in results]

    def test_search_empty_returns_nothing(self, tmp_vault):
        from zara.retrieval.keyword import KeywordIndex
        ki = KeywordIndex()
        results = ki.search("")
        assert results == []

    def test_noise_not_indexed(self, tmp_vault):
        from zara.retrieval.keyword import KeywordIndex
        from zara.memory.models import VaultNote
        ki = KeywordIndex()
        results = ki.search("xyzzy_nonexistent_term_12345")
        assert results == []


# ── hybrid retrieval ───────────────────────────────────────────────────────

class TestHybridRetrieval:
    def test_rrf_merge_deduplicates(self):
        from zara.retrieval.hybrid import _rrf_merge
        from zara.memory.models import RetrievedChunk

        chunk_a = RetrievedChunk(note_path="/a.md", note_title="A", content="shared content here", score=0.9, source="vector")
        chunk_b = RetrievedChunk(note_path="/a.md", note_title="A", content="shared content here", score=0.8, source="keyword")
        chunk_c = RetrievedChunk(note_path="/b.md", note_title="B", content="other content there", score=0.7, source="keyword")

        merged = _rrf_merge([chunk_a], [chunk_b, chunk_c])
        # Should deduplicate chunk_a and chunk_b (same note + content prefix)
        paths = [c.note_path for c in merged]
        assert paths.count("/a.md") == 1


# ── context packing ────────────────────────────────────────────────────────

class TestContextPacking:
    def test_respects_token_budget(self):
        from zara.retrieval.context import pack_context
        from zara.memory.models import RetrievedChunk

        chunks = [
            RetrievedChunk(note_path=f"/note{i}.md", note_title=f"Note {i}",
                           content="x " * 300, score=0.9 - i * 0.1, source="vector")
            for i in range(10)
        ]
        packet = pack_context(chunks, "test query", token_budget=500)
        assert packet.token_count <= 600  # allow small overshoot from estimate

    def test_citations_populated(self):
        from zara.retrieval.context import pack_context
        from zara.memory.models import RetrievedChunk

        chunks = [
            RetrievedChunk(note_path="/akmal.md", note_title="Akmal", content="short", score=0.9, source="vector")
        ]
        packet = pack_context(chunks, "who is Akmal")
        assert any("Akmal" in c for c in packet.citations)
