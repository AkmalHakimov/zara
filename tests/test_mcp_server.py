from unittest.mock import MagicMock, patch


def test_search_memory_caps_result_count():
    from zara.mcp_server import search_memory

    pipeline = MagicMock()
    pipeline.retrieve.return_value = [{"note_title": str(i)} for i in range(30)]
    with patch("zara.mcp_server.get_pipeline", return_value=pipeline):
        result = search_memory("project", top_k=100)

    pipeline.retrieve.assert_called_once_with("project", top_k=20)
    assert len(result["results"]) == 20


def test_get_memory_context_returns_sources():
    from zara.mcp_server import get_memory_context

    pipeline = MagicMock()
    pipeline._build_context.return_value = (
        "[Zara]\nPersonal memory agent",
        [{"title": "Zara", "path": "/vault/Zara.md"}],
        {},
    )
    with patch("zara.mcp_server.get_pipeline", return_value=pipeline):
        result = get_memory_context("what is Zara?", token_budget=50)

    assert result["context"].startswith("[Zara]")
    assert result["sources"][0]["title"] == "Zara"
    assert pipeline._build_context.call_args.kwargs["token_budget"] == 500


def test_remember_uses_openclaw_source_by_default():
    from zara.mcp_server import remember

    pipeline = MagicMock()
    pipeline.process_text.return_value = {"notes_saved": 1}
    with patch("zara.mcp_server.get_pipeline", return_value=pipeline):
        result = remember("Akmal prefers concise answers.")

    pipeline.process_text.assert_called_once_with(
        "Akmal prefers concise answers.",
        source="openclaw",
    )
    assert result["notes_saved"] == 1
