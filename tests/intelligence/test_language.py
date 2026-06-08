"""
Language detection and style analysis tests.

No network access required.  All detections are pure-Python.
"""
from __future__ import annotations

import pytest

from zara.intelligence.language import LanguageDetector, LanguageStyleService
from zara.storage.sqlite_adapter import make_sqlite_connection, SQLiteStyleRepository
from zara.storage.base import StyleProfile


@pytest.fixture()
def detector():
    return LanguageDetector()


@pytest.fixture()
def style_repo():
    conn = make_sqlite_connection(":memory:")
    repo = SQLiteStyleRepository(conn)
    yield repo
    conn.close()


@pytest.fixture()
def style_svc(style_repo):
    return LanguageStyleService(style_repo)


# ── Language detection ────────────────────────────────────────────────────────

class TestLanguageDetector:
    def test_detects_english(self, detector):
        r = detector.detect("Hello, how are you doing today? I am fine.")
        assert r.message_language == "en"
        assert r.script == "latin"

    def test_detects_russian_cyrillic(self, detector):
        r = detector.detect("Привет, как дела? Всё хорошо!")
        assert r.message_language == "ru"
        assert r.script == "cyrillic"

    def test_detects_uzbek_latin(self, detector):
        r = detector.detect("Salom, men yaxshiman. Bugun ish ko'p.")
        assert r.message_language == "uz"
        assert r.script == "latin"

    def test_detects_uzbek_cyrillic(self, detector):
        # Uzbek Cyrillic has ў, қ, ғ
        r = detector.detect("Ассалому алайкум, қандайсиз? Яхшиман.")
        # Should be cyrillic script
        assert r.script == "cyrillic"

    def test_detects_mixed_script(self, detector):
        # Approximately equal Cyrillic and Latin content — neither ratio exceeds 0.8
        r = detector.detect("Привет! Hello world, привет мир! This is mixed text about всё.")
        assert r.script == "mixed"
        assert r.message_language == "mixed"

    def test_empty_text(self, detector):
        r = detector.detect("")
        assert r.message_language == "en"
        assert r.confidence < 0.5

    def test_whitespace_only(self, detector):
        r = detector.detect("   ")
        assert r.message_language == "en"

    def test_english_high_confidence(self, detector):
        r = detector.detect("The quick brown fox jumps over the lazy dog. This is a test.")
        assert r.confidence > 0.8

    def test_result_has_required_keys(self, detector):
        r = detector.detect("hello")
        d = r.to_dict()
        assert "message_language" in d
        assert "preferred_language" in d
        assert "script" in d

    def test_uzbek_apostrophe_hint(self, detector):
        r = detector.detect("men o'qiyman va siz ham o'qing")
        # o' is a strong Uzbek Latin signal
        assert r.message_language == "uz"


# ── LanguageStyleService ──────────────────────────────────────────────────────

class TestLanguageStyleService:
    def test_analyze_message_requires_tenant(self, style_svc):
        with pytest.raises(ValueError):
            style_svc.analyze_message("", "hello")

    def test_analyze_message_returns_dict(self, style_svc):
        result = style_svc.analyze_message("alice", "hello world")
        assert isinstance(result, dict)
        assert "message_language" in result

    def test_get_response_guidance_requires_tenant(self, style_svc):
        with pytest.raises(ValueError):
            style_svc.get_response_guidance(None, "text")

    def test_get_response_guidance_has_keys(self, style_svc):
        g = style_svc.get_response_guidance("alice", "hello")
        assert "language" in g
        assert "formality" in g
        assert "length_hint" in g

    def test_observe_builds_profile(self, style_svc, style_repo):
        for _ in range(5):
            style_svc.observe_message("alice", "Hello! How are you? I am fine.")
        p = style_repo.get("alice")
        assert p is not None
        assert p.sample_count == 5
        assert p.avg_message_length > 0

    def test_observe_profiles_separate_by_tenant(self, style_svc, style_repo):
        for _ in range(3):
            style_svc.observe_message("alice", "Привет, как дела?")
        for _ in range(3):
            style_svc.observe_message("bob", "Hello, how are you?")

        alice = style_repo.get("alice")
        bob = style_repo.get("bob")

        assert alice.tenant_id == "alice"
        assert bob.tenant_id == "bob"
        # After 3 samples, language should be updated
        assert alice.preferred_language == "ru"
        assert bob.preferred_language == "en"

    def test_observe_tracks_list_usage(self, style_svc, style_repo):
        style_svc.observe_message(
            "alice",
            "Here are my items:\n- item 1\n- item 2\n- item 3"
        )
        p = style_repo.get("alice")
        assert p.uses_lists is True

    def test_observe_tracks_markdown(self, style_svc, style_repo):
        style_svc.observe_message("alice", "This is **bold** and `code`.")
        p = style_repo.get("alice")
        assert p.uses_markdown is True

    def test_guidance_reflects_profile(self, style_svc, style_repo):
        # Seed 3 Russian messages so preferred_language updates
        for _ in range(3):
            style_svc.observe_message("alice", "Привет! Как дела у тебя сегодня?")

        g = style_svc.get_response_guidance("alice", "Привет!")
        assert g["language"]["message_language"] == "ru"
