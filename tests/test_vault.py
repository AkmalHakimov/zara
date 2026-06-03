"""
Tests for vault graph operations.
"""
import pytest
from pathlib import Path


@pytest.fixture
def sample_vault(tmp_path):
    """Create a mini vault for graph tests."""
    from zara.memory.vault import write_note
    (tmp_path / "people").mkdir()
    (tmp_path / "projects").mkdir()
    (tmp_path / "memories" / "facts").mkdir(parents=True)

    write_note(tmp_path / "people" / "Akmal.md",
               "[[Akmal]] works on [[Zara]] with [[Aziz]].",
               {"title": "Akmal", "tags": ["person"]})
    write_note(tmp_path / "projects" / "Zara.md",
               "[[Zara]] is a project by [[Akmal]].",
               {"title": "Zara", "tags": ["project"]})
    write_note(tmp_path / "people" / "Aziz.md",
               "[[Aziz]] is a contact of [[Akmal]].",
               {"title": "Aziz", "tags": ["person"]})
    return tmp_path


class TestGraphOperations:
    def test_backlink_index(self, sample_vault):
        from zara.memory.vault import build_backlink_index
        index = build_backlink_index(sample_vault)
        assert "Akmal" in index
        # Both Zara.md and Aziz.md link to Akmal
        assert len(index["Akmal"]) >= 1

    def test_resolve_wikilink(self, sample_vault):
        from zara.memory.vault import resolve_wikilink
        path = resolve_wikilink("Zara", base=sample_vault)
        assert path is not None
        assert path.stem == "Zara"

    def test_resolve_wikilink_case_insensitive(self, sample_vault):
        from zara.memory.vault import resolve_wikilink
        path = resolve_wikilink("zara", base=sample_vault)
        assert path is not None

    def test_graph_expansion(self, sample_vault):
        from zara.memory.graph import expand_graph
        seed = [sample_vault / "people" / "Akmal.md"]
        expanded = expand_graph(seed, depth=1, max_nodes=5)
        titles = [n.title for n in expanded]
        # Akmal.md links to Zara and Aziz → should expand to those
        assert len(expanded) >= 1

    def test_graph_expansion_respects_max(self, sample_vault):
        from zara.memory.graph import expand_graph
        seed = [sample_vault / "people" / "Akmal.md"]
        expanded = expand_graph(seed, depth=2, max_nodes=1)
        assert len(expanded) <= 1

    def test_graph_summary(self, sample_vault):
        from zara.memory.graph import print_graph_summary
        import zara.config as cfg
        # Temporarily patch vault path
        original = cfg.VAULT_PATH
        cfg.VAULT_PATH = sample_vault
        try:
            summary = print_graph_summary()
            assert "Notes" in summary
            assert "Links" in summary
        finally:
            cfg.VAULT_PATH = original
