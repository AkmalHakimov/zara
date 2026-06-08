"""
MemoryService and UserContextService contract tests.

All tests use in-memory SQLite — no network access required.
"""
from __future__ import annotations

import pytest

from zara.storage.sqlite_adapter import (
    make_sqlite_connection,
    SQLiteMemoryRepository,
    SQLiteStyleRepository,
    SQLiteGraphRepository,
)
from zara.memory.services import MemoryService, UserContextService
from zara.intelligence.language import LanguageStyleService
from zara.memory.factory import create_sqlite_memory_platform


@pytest.fixture()
def repos():
    conn = make_sqlite_connection(":memory:")
    mem = SQLiteMemoryRepository(conn)
    style = SQLiteStyleRepository(conn)
    graph = SQLiteGraphRepository(conn)
    yield mem, style, graph
    conn.close()


@pytest.fixture()
def memory_svc(repos):
    mem, _, graph = repos
    return MemoryService(mem, graph)


@pytest.fixture()
def context_svc(repos):
    mem, style, graph = repos
    mem_svc = MemoryService(mem, graph)
    style_svc = LanguageStyleService(style)
    return UserContextService(mem_svc, style_svc)


# ── MemoryService ─────────────────────────────────────────────────────────────

class TestMemoryService:
    def test_learn_exchange_saves_memory(self, memory_svc, repos):
        mem, _, _ = repos
        memory_svc.learn_exchange(
            tenant_id="alice",
            user_message="I want to build a mobile app",
            assistant_message="That's great! What platform?",
            source="test",
        )
        mems = mem.find_by_tenant("alice")
        assert len(mems) >= 1
        assert all(m.tenant_id == "alice" for m in mems)

    def test_learn_exchange_requires_tenant(self, memory_svc):
        with pytest.raises(ValueError):
            memory_svc.learn_exchange("", "msg", "resp", "test")

    def test_list_memories_returns_only_own_tenant(self, memory_svc, repos):
        mem, _, _ = repos
        memory_svc.learn_exchange("alice", "Alice is building a mobile application", "That sounds exciting!", "test")
        memory_svc.learn_exchange("bob", "Bob prefers working on backend systems", "Great choice for reliability!", "test")

        alice_list = memory_svc.list_memories("alice")
        bob_list = memory_svc.list_memories("bob")

        alice_ids = {m["tenant_id"] for m in alice_list}
        bob_ids = {m["tenant_id"] for m in bob_list}

        assert alice_ids == {"alice"}
        assert bob_ids == {"bob"}

    def test_list_memories_requires_tenant(self, memory_svc):
        with pytest.raises(ValueError):
            memory_svc.list_memories(None)

    def test_graph_requires_tenant(self, memory_svc):
        with pytest.raises(ValueError):
            memory_svc.graph("")

    def test_graph_returns_correct_shape(self, memory_svc):
        result = memory_svc.graph("alice")
        assert "nodes" in result
        assert "edges" in result
        assert isinstance(result["nodes"], list)
        assert isinstance(result["edges"], list)

    def test_graph_only_returns_own_tenant_nodes(self, memory_svc, repos):
        _, _, graph = repos
        from zara.storage.base import GraphNode, GraphEdge
        graph.upsert_node(GraphNode(id="n1", tenant_id="alice", node_type="person", label="X"))
        graph.upsert_node(GraphNode(id="n2", tenant_id="bob", node_type="person", label="Y"))

        result = memory_svc.graph("alice")
        assert all(n["id"] in {"n1"} for n in result["nodes"])
        assert not any(n["id"] == "n2" for n in result["nodes"])

    def test_short_exchange_skipped(self, memory_svc, repos):
        mem, _, _ = repos
        memory_svc.learn_exchange("alice", "hi", "hey", "test")
        # Short exchange should be skipped (combined < 20 chars)
        mems = mem.find_by_tenant("alice")
        assert len(mems) == 0

    def test_list_with_type_filter(self, memory_svc, repos):
        mem, _, _ = repos
        from zara.storage.base import MemoryRecord
        import uuid
        mem.save(MemoryRecord(id=str(uuid.uuid4()), tenant_id="alice", memory_type="preference", text="likes dark mode"))
        mem.save(MemoryRecord(id=str(uuid.uuid4()), tenant_id="alice", memory_type="task", text="buy groceries"))

        prefs = memory_svc.list_memories("alice", memory_type="preference")
        tasks = memory_svc.list_memories("alice", memory_type="task")

        assert all(m["type"] == "preference" for m in prefs)
        assert all(m["type"] == "task" for m in tasks)

    def test_search_memories_is_tenant_scoped(self, memory_svc, repos):
        mem, _, _ = repos
        from zara.storage.base import MemoryRecord
        mem.save(MemoryRecord(
            tenant_id="alice", memory_type="fact", text="Alice likes hiking"
        ))
        mem.save(MemoryRecord(
            tenant_id="bob", memory_type="fact", text="Bob likes hiking"
        ))

        results = memory_svc.search_memories("alice", "hiking")

        assert results
        assert {item["tenant_id"] for item in results} == {"alice"}


class TestPublicFactory:
    def test_factory_hides_repository_wiring_and_resolves_identity(self):
        platform = create_sqlite_memory_platform()
        try:
            first = platform.tenants.resolve_or_create("telegram", "123")
            second = platform.tenants.resolve_or_create("telegram", "123")
            other = platform.tenants.resolve_or_create("telegram", "456")

            assert first.tenant_id == second.tenant_id
            assert first.tenant_id != other.tenant_id
            assert platform.memory.list_memories(first.tenant_id) == []
        finally:
            platform.close()


# ── UserContextService ────────────────────────────────────────────────────────

class TestUserContextService:
    def test_build_context_requires_tenant(self, context_svc):
        with pytest.raises(ValueError):
            context_svc.build_context("", "hello", [])

    def test_build_context_returns_required_keys(self, context_svc):
        result = context_svc.build_context(
            tenant_id="alice",
            message="What should I work on today?",
            recent_messages=[],
        )
        required = {"profile", "style", "language", "conversation_summary",
                    "memories", "context_text", "sources"}
        assert required.issubset(result.keys())

    def test_build_context_language_field(self, context_svc):
        result = context_svc.build_context("alice", "hello world", [])
        lang = result["language"]
        assert "message_language" in lang
        assert "preferred_language" in lang
        assert "script" in lang

    def test_build_context_includes_recent_messages(self, context_svc):
        recent = [
            {"role": "user", "content": "tell me about python"},
            {"role": "assistant", "content": "Python is great for data science"},
        ]
        result = context_svc.build_context("alice", "more about it", recent)
        assert "USER" in result["conversation_summary"] or "USER" in result["context_text"]

    def test_build_context_does_not_leak_across_tenants(self, context_svc, repos):
        mem, _, _ = repos
        from zara.storage.base import MemoryRecord
        import uuid
        mem.save(MemoryRecord(
            id=str(uuid.uuid4()), tenant_id="alice", memory_type="fact",
            text="Alice works at ACME Corp", source="test",
        ))

        result_bob = context_svc.build_context("bob", "where do I work?", [])
        combined = result_bob["context_text"] + " ".join(
            m.get("text", "") for m in result_bob["memories"]
        )
        assert "ACME Corp" not in combined
