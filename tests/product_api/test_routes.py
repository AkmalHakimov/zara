"""
Tests for Telegram product API routes.

Covers:
- POST /api/telegram/auth with valid initData → 200 + token
- POST /api/telegram/auth with invalid initData → 401
- POST /api/telegram/auth with expired initData → 401
- POST /api/research with a safe query → 200
- POST /api/research with missing query → 422
- GET /api/health returns ok
"""
from __future__ import annotations
import os
import pytest
from fastapi.testclient import TestClient

from bot.telegram_auth import make_test_init_data

BOT_TOKEN = "123456:ABCtest_fake_token_for_tests_only"


@pytest.fixture(scope="module")
def client():
    os.environ["TELEGRAM_BOT_TOKEN"] = BOT_TOKEN

    from api.main import app
    from api.deps import get_memory_service, get_context_service
    from api.services.memory_protocol import FakeMemoryService, FakeContextService

    app.dependency_overrides[get_memory_service] = lambda: FakeMemoryService()
    app.dependency_overrides[get_context_service] = lambda: FakeContextService()

    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    app.dependency_overrides.clear()


# ── Health ───────────────────────────────────────────────────────────────────

class TestHealth:
    def test_health(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


# ── Telegram auth endpoint ────────────────────────────────────────────────────

class TestTelegramAuth:
    def test_valid_init_data_returns_token(self, client):
        init_data = make_test_init_data(user_id=42, first_name="Akmal", bot_token=BOT_TOKEN)
        r = client.post("/api/telegram/auth",
                        json={"init_data": init_data})
        assert r.status_code == 200
        body = r.json()
        assert "token" in body
        assert body["tenant_id"]
        assert body["tenant_id"] != "tg:42"
        assert body["user"]["first_name"] == "Akmal"

    def test_invalid_init_data_returns_401(self, client):
        r = client.post("/api/telegram/auth",
                        json={"init_data": "completely=invalid&hash=abc123"})
        assert r.status_code == 401

    def test_garbage_returns_401(self, client):
        r = client.post("/api/telegram/auth",
                        json={"init_data": "not_init_data_at_all"})
        assert r.status_code == 401

    def test_empty_string_returns_401(self, client):
        r = client.post("/api/telegram/auth",
                        json={"init_data": ""})
        assert r.status_code in (401, 422)

    def test_expired_init_data_returns_401(self, client):
        expired = make_test_init_data(
            user_id=1, first_name="Old", bot_token=BOT_TOKEN,
            auth_date_offset=-(3700),
        )
        r = client.post("/api/telegram/auth",
                        json={"init_data": expired})
        assert r.status_code == 401

    def test_tenant_id_never_from_query_param(self, client):
        """Supplying tenant_id as a query param must not grant access."""
        r = client.post("/api/telegram/auth?tenant_id=tg:99",
                        json={"init_data": "garbage&hash=abc"})
        assert r.status_code in (401, 422)

    def test_issued_token_authenticates_api(self, client):
        init_data = make_test_init_data(
            user_id=52, first_name="Bearer", bot_token=BOT_TOKEN
        )
        auth = client.post("/api/telegram/auth", json={"init_data": init_data})
        token = auth.json()["token"]
        me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["tenant_id"] == auth.json()["tenant_id"]

    def test_tampered_token_is_rejected(self, client):
        init_data = make_test_init_data(
            user_id=53, first_name="Tamper", bot_token=BOT_TOKEN
        )
        auth = client.post("/api/telegram/auth", json={"init_data": init_data})
        token = auth.json()["token"]
        me = client.get(
            "/api/me",
            headers={"Authorization": f"Bearer {token[:-1]}x"},
        )
        assert me.status_code == 401


# ── Research endpoint ─────────────────────────────────────────────────────────

class TestResearch:
    def test_valid_query_returns_200(self, client):
        init_data = make_test_init_data(user_id=42, first_name="Akmal", bot_token=BOT_TOKEN)
        r = client.post("/api/research",
                        json={"query": "what is the capital of France"},
                        headers={"X-Telegram-InitData": init_data})
        # May hit real network or return quickly — key assertions are structure
        assert r.status_code in (200, 503)
        if r.status_code == 200:
            body = r.json()
            assert "answer" in body or "query" in body

    def test_missing_query_returns_422(self, client):
        init_data = make_test_init_data(user_id=42, first_name="Akmal", bot_token=BOT_TOKEN)
        r = client.post("/api/research", json={},
                        headers={"X-Telegram-InitData": init_data})
        assert r.status_code == 422

    def test_empty_query_returns_422_or_400(self, client):
        init_data = make_test_init_data(user_id=42, first_name="Akmal", bot_token=BOT_TOKEN)
        r = client.post("/api/research", json={"query": ""},
                        headers={"X-Telegram-InitData": init_data})
        assert r.status_code in (400, 422)

    def test_research_requires_auth(self, client):
        r = client.post("/api/research", json={"query": "market"})
        assert r.status_code == 401
