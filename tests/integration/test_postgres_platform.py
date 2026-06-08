import os
import uuid

import pytest


DATABASE_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="TEST_DATABASE_URL is not configured",
)


class _Extractor:
    def extract(self, **kwargs):
        return [{
            "category": "preference",
            "text": kwargs["user_message"],
            "confidence": 0.95,
            "links": ["Zara"],
            "tags": ["preference"],
        }]


def test_postgres_platform_and_sessions_are_tenant_isolated():
    from bot.sessions import PostgresSessionStore
    from zara.memory.factory import create_postgres_memory_platform

    platform = create_postgres_memory_platform(DATABASE_URL)
    sessions = PostgresSessionStore(DATABASE_URL)
    suffix = uuid.uuid4().hex
    alice = platform.tenants.resolve_or_create("test", f"alice-{suffix}")
    bob = platform.tenants.resolve_or_create("test", f"bob-{suffix}")
    platform.memory._extractor = _Extractor()

    platform.memory.learn_exchange(
        alice.tenant_id,
        "Menga qisqa javob ber",
        "Tushundim.",
        "integration-test",
    )
    platform.language_style.observe_message(alice.tenant_id, "Qisqa javob ber")
    sessions.append_turn(alice.tenant_id, "hello", "salom")
    action_id = sessions.store_pending(alice.tenant_id, {"action": "test"})

    assert platform.memory.search_memories(alice.tenant_id, "qisqa")
    assert platform.memory.search_memories(bob.tenant_id, "qisqa") == []
    assert platform.memory.graph(alice.tenant_id)["nodes"]
    assert platform.memory.graph(bob.tenant_id)["nodes"] == []
    assert sessions.get_history(alice.tenant_id)[-1]["content"] == "salom"
    assert sessions.pop_pending(bob.tenant_id, action_id) is None
    assert sessions.pop_pending(alice.tenant_id, action_id) == {"action": "test"}

    sessions.close()
    platform.close()
