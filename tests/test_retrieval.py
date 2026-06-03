"""
Integration-style tests for retrieval components.
Uses real ChromaDB (local) but mocks embeddings to avoid API calls.
"""
import pytest
from unittest.mock import patch
import numpy as np


def _fake_embed(texts):
    """Return deterministic fake embeddings."""
    rng = np.random.default_rng(42)
    return rng.random((len(texts), 384)).tolist()


@pytest.fixture
def tmp_vector_store(tmp_path):
    with patch("zara.retrieval.embeddings.embed", side_effect=_fake_embed):
        from zara.retrieval.vector_store import VectorStore
        vs = VectorStore(path=tmp_path / "chroma")
        yield vs


class TestVectorStore:
    def test_upsert_and_query(self, tmp_vector_store):
        from zara.memory.models import VaultNote
        note = VaultNote(
            path="/test/zara.md",
            title="Zara",
            content="Akmal is building Zara as a personal AI second brain.",
            tags=["project"],
            links=["Akmal"],
        )
        with patch("zara.retrieval.embeddings.embed", side_effect=_fake_embed):
            n = tmp_vector_store.upsert_note(note)
        assert n > 0
        assert tmp_vector_store.count() > 0

    def test_query_returns_chunks(self, tmp_vector_store):
        from zara.memory.models import VaultNote
        note = VaultNote(
            path="/test/memory.md",
            title="Memory System",
            content="The memory system uses ChromaDB for vector search.",
            tags=["memory"],
            links=["ChromaDB"],
        )
        with patch("zara.retrieval.embeddings.embed", side_effect=_fake_embed):
            tmp_vector_store.upsert_note(note)
            results = tmp_vector_store.query("vector search", top_k=5)
        assert isinstance(results, list)

    def test_delete_removes_chunks(self, tmp_vector_store):
        from zara.memory.models import VaultNote
        note = VaultNote(
            path="/delete/me.md",
            title="Delete Me",
            content="This note should be deleted.",
            tags=[],
            links=[],
        )
        with patch("zara.retrieval.embeddings.embed", side_effect=_fake_embed):
            tmp_vector_store.upsert_note(note)
        initial_count = tmp_vector_store.count()
        tmp_vector_store.delete_note("/delete/me.md")
        assert tmp_vector_store.count() < initial_count
