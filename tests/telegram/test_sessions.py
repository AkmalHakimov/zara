from bot.sessions import SessionStore


def test_sqlite_sessions_and_pending_actions_survive_reopen(tmp_path):
    path = tmp_path / "sessions.db"
    first = SessionStore(path)
    first.append_turn("tenant-a", "hello", "salom")
    action_id = first.store_pending("tenant-a", {"action": "test", "value": 1})
    first.close()

    second = SessionStore(path)
    assert second.get_history("tenant-a")[-1]["content"] == "salom"
    assert second.pop_pending("tenant-b", action_id) is None
    assert second.pop_pending("tenant-a", action_id) == {
        "action": "test",
        "value": 1,
    }
    assert second.pop_pending("tenant-a", action_id) is None
    second.close()
