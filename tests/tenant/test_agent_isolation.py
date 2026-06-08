from zara import config
from zara.core import agent


def test_multi_tenant_tool_schema_excludes_machine_credentials(monkeypatch):
    monkeypatch.setattr(config, "LEGACY_INTEGRATIONS_ENABLED", False)
    names = {item["function"]["name"] for item in agent._openai_tools_schema()}
    assert not names.intersection(agent.PERSONAL_CONNECTOR_TOOLS)
    assert {"search_memory", "save_memory", "web_search"}.issubset(names)


def test_legacy_single_owner_can_enable_personal_tools(monkeypatch):
    monkeypatch.setattr(config, "LEGACY_INTEGRATIONS_ENABLED", True)
    names = {item["function"]["name"] for item in agent._openai_tools_schema()}
    assert "gmail_search" in names
    assert "calendar_read" in names
