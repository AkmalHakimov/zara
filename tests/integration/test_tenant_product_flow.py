from zara.memory.factory import create_sqlite_memory_platform


class _Extractor:
    def extract(self, **kwargs):
        return [{
            "category": "preference",
            "text": kwargs["user_message"],
            "confidence": 0.95,
            "links": ["Zara"],
            "tags": ["preference"],
            "summary": kwargs["user_message"],
        }]


def test_two_telegram_users_have_isolated_context_and_graph():
    platform = create_sqlite_memory_platform(":memory:")
    platform.memory._extractor = _Extractor()
    alice = platform.tenants.resolve_or_create("telegram", "100", display_name="Alice")
    bob = platform.tenants.resolve_or_create("telegram", "200", display_name="Bob")

    platform.language_style.observe_message(alice.tenant_id, "Menga qisqa javob ber")
    platform.memory.learn_exchange(
        alice.tenant_id,
        "Menga qisqa javob ber",
        "Tushundim.",
        "telegram",
    )

    alice_context = platform.context.build_context(
        alice.tenant_id, "qisqa javob", [], 2000
    )
    bob_context = platform.context.build_context(
        bob.tenant_id, "qisqa javob", [], 2000
    )

    assert alice.tenant_id != bob.tenant_id
    assert alice_context["memories"]
    assert bob_context["memories"] == []
    assert platform.memory.graph(alice.tenant_id)["nodes"]
    assert platform.memory.graph(bob.tenant_id)["nodes"] == []
