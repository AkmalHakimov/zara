"""
Tenant isolation tests.

Proves that:
- Tenant A cannot retrieve Tenant B's memories.
- Identical note titles remain separate across tenants.
- Style profiles remain separate.
- Graph responses contain only the requested tenant.
- Every public repository/service method rejects a missing or empty tenant_id.

No network access required.  All tests use in-memory SQLite.
"""
from __future__ import annotations

import uuid

import pytest

from zara.storage.sqlite_adapter import make_sqlite_connection, SQLiteMemoryRepository, SQLiteStyleRepository, SQLiteGraphRepository
from zara.storage.base import MemoryRecord, StyleProfile, GraphNode, GraphEdge
from zara.tenancy.models import validate_tenant_id


@pytest.fixture()
def conn():
    c = make_sqlite_connection(":memory:")
    yield c
    c.close()


@pytest.fixture()
def mem_repo(conn):
    return SQLiteMemoryRepository(conn)


@pytest.fixture()
def style_repo(conn):
    return SQLiteStyleRepository(conn)


@pytest.fixture()
def graph_repo(conn):
    return SQLiteGraphRepository(conn)


def _save_memory(repo, tenant_id: str, text: str) -> MemoryRecord:
    r = MemoryRecord(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        memory_type="fact",
        text=text,
        source="test",
    )
    return repo.save(r)


# ── Cross-tenant memory isolation ─────────────────────────────────────────────

class TestMemoryIsolation:
    def test_tenant_a_cannot_see_tenant_b_memories(self, mem_repo):
        _save_memory(mem_repo, "alice", "Alice's secret project")
        _save_memory(mem_repo, "bob", "Bob's confidential info")

        alice_mems = mem_repo.find_by_tenant("alice")
        bob_mems = mem_repo.find_by_tenant("bob")

        alice_texts = {m.text for m in alice_mems}
        bob_texts = {m.text for m in bob_mems}

        assert "Alice's secret project" in alice_texts
        assert "Bob's confidential info" not in alice_texts
        assert "Bob's confidential info" in bob_texts
        assert "Alice's secret project" not in bob_texts

    def test_identical_titles_separate_across_tenants(self, mem_repo):
        _save_memory(mem_repo, "alice", "My project is Zara")
        _save_memory(mem_repo, "bob", "My project is Zara")

        alice_mems = mem_repo.find_by_tenant("alice")
        bob_mems = mem_repo.find_by_tenant("bob")

        # Both have the same text but belong to different tenants
        assert all(m.tenant_id == "alice" for m in alice_mems)
        assert all(m.tenant_id == "bob" for m in bob_mems)
        assert len(alice_mems) == 1
        assert len(bob_mems) == 1

    def test_identical_ids_cannot_overwrite_another_tenant(self, mem_repo):
        shared_id = "same-record-id"
        mem_repo.save(MemoryRecord(
            id=shared_id,
            tenant_id="alice",
            memory_type="fact",
            text="Alice fact",
        ))
        mem_repo.save(MemoryRecord(
            id=shared_id,
            tenant_id="bob",
            memory_type="fact",
            text="Bob fact",
        ))

        assert mem_repo.find_by_tenant("alice")[0].text == "Alice fact"
        assert mem_repo.find_by_tenant("bob")[0].text == "Bob fact"

    def test_search_restricted_to_tenant(self, mem_repo):
        _save_memory(mem_repo, "alice", "I love hiking in the mountains")
        _save_memory(mem_repo, "bob", "I love hiking near the sea")

        alice_results = mem_repo.search("alice", "hiking")
        bob_results = mem_repo.search("bob", "hiking")

        assert all(m.tenant_id == "alice" for m in alice_results)
        assert all(m.tenant_id == "bob" for m in bob_results)

    def test_delete_only_removes_own_tenant(self, mem_repo):
        _save_memory(mem_repo, "alice", "Alice fact")
        _save_memory(mem_repo, "bob", "Bob fact")

        mem_repo.delete_by_tenant("alice")

        assert mem_repo.find_by_tenant("alice") == []
        assert len(mem_repo.find_by_tenant("bob")) == 1


# ── Style profile isolation ────────────────────────────────────────────────────

class TestStyleIsolation:
    def test_style_profiles_separate(self, style_repo):
        alice_style = StyleProfile(
            tenant_id="alice",
            preferred_language="en",
            formality="formal",
        )
        bob_style = StyleProfile(
            tenant_id="bob",
            preferred_language="ru",
            formality="casual",
        )
        style_repo.save(alice_style)
        style_repo.save(bob_style)

        alice = style_repo.get("alice")
        bob = style_repo.get("bob")

        assert alice.preferred_language == "en"
        assert alice.formality == "formal"
        assert bob.preferred_language == "ru"
        assert bob.formality == "casual"

    def test_unknown_tenant_returns_none(self, style_repo):
        assert style_repo.get("nobody") is None

    def test_style_delete_only_own_tenant(self, style_repo):
        style_repo.save(StyleProfile(tenant_id="alice"))
        style_repo.save(StyleProfile(tenant_id="bob"))

        style_repo.delete("alice")

        assert style_repo.get("alice") is None
        assert style_repo.get("bob") is not None


# ── Graph isolation ───────────────────────────────────────────────────────────

class TestGraphIsolation:
    def test_graph_nodes_restricted_to_tenant(self, graph_repo):
        graph_repo.upsert_node(GraphNode(
            id="alice-node-1", tenant_id="alice",
            node_type="person", label="Alice's friend",
        ))
        graph_repo.upsert_node(GraphNode(
            id="bob-node-1", tenant_id="bob",
            node_type="project", label="Bob's project",
        ))

        alice_nodes = graph_repo.get_nodes("alice")
        bob_nodes = graph_repo.get_nodes("bob")

        assert all(n.tenant_id == "alice" for n in alice_nodes)
        assert all(n.tenant_id == "bob" for n in bob_nodes)
        assert len(alice_nodes) == 1
        assert len(bob_nodes) == 1

    def test_graph_edges_restricted_to_tenant(self, graph_repo):
        graph_repo.upsert_node(GraphNode(id="a1", tenant_id="alice", node_type="person", label="A"))
        graph_repo.upsert_node(GraphNode(id="a2", tenant_id="alice", node_type="project", label="B"))
        graph_repo.upsert_node(GraphNode(id="b1", tenant_id="bob", node_type="person", label="C"))
        graph_repo.upsert_node(GraphNode(id="b2", tenant_id="bob", node_type="project", label="D"))

        graph_repo.upsert_edge(GraphEdge(id="e-alice", tenant_id="alice", source="a1", target="a2"))
        graph_repo.upsert_edge(GraphEdge(id="e-bob", tenant_id="bob", source="b1", target="b2"))

        alice_edges = graph_repo.get_edges("alice")
        bob_edges = graph_repo.get_edges("bob")

        assert all(e.tenant_id == "alice" for e in alice_edges)
        assert all(e.tenant_id == "bob" for e in bob_edges)

    def test_graph_delete_only_own_tenant(self, graph_repo):
        graph_repo.upsert_node(GraphNode(id="a1", tenant_id="alice", node_type="fact", label="A"))
        graph_repo.upsert_node(GraphNode(id="b1", tenant_id="bob", node_type="fact", label="B"))

        graph_repo.delete_by_tenant("alice")

        assert graph_repo.get_nodes("alice") == []
        assert len(graph_repo.get_nodes("bob")) == 1


# ── Tenant ID validation ──────────────────────────────────────────────────────

class TestTenantIdValidation:
    def test_validate_empty_string_raises(self):
        with pytest.raises(ValueError, match="required"):
            validate_tenant_id("")

    def test_validate_none_raises(self):
        with pytest.raises(ValueError, match="required"):
            validate_tenant_id(None)

    def test_validate_valid_ids(self):
        assert validate_tenant_id("alice") == "alice"
        assert validate_tenant_id("user-123") == "user-123"
        assert validate_tenant_id("12345678") == "12345678"
        assert validate_tenant_id("user@example.com") == "user@example.com"

    def test_mem_repo_rejects_empty_tenant(self, mem_repo):
        with pytest.raises(ValueError):
            mem_repo.find_by_tenant("")

    def test_mem_repo_rejects_none_tenant(self, mem_repo):
        with pytest.raises(ValueError):
            mem_repo.find_by_tenant(None)

    def test_style_repo_rejects_empty_tenant(self, style_repo):
        with pytest.raises(ValueError):
            style_repo.get("")

    def test_graph_repo_rejects_empty_tenant(self, graph_repo):
        with pytest.raises(ValueError):
            graph_repo.get_nodes("")
