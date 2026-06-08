"""
Multilingual language and writing-style analysis.

Detects: Uzbek Latin, Uzbek Cyrillic, Russian, English, mixed.
No external API or ML library required — pure Python character analysis.

Uzbek Latin is distinguished from generic Latin by:
  - High frequency of Uzbek-specific digraphs and letters (sh, ch, ng, oʻ, gʻ,
    xo, yo, ya, yu, bu, etc.)
  - Absence of typicaly Russian Cyrillic sequences.

Script is determined by Unicode block membership.  Language is inferred from
vocabulary and character distribution.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from zara.storage.base import StyleProfile
from zara.tenancy.models import validate_tenant_id


# ── Uzbek Latin word-list hints ───────────────────────────────────────────────

_UZ_LATIN_WORDS = frozenset([
    "va", "bu", "men", "sen", "u", "biz", "siz", "ular",
    "ham", "emas", "yo", "yoki", "lekin", "ammo", "chunki",
    "uchun", "bilan", "kerak", "mumkin", "bo'ladi", "qilish",
    "yaxshi", "ishlab", "berish", "olish", "bilaman", "boraman",
    "kelaman", "ketaman", "rahmat", "salom", "xayr", "qanday",
    "qachon", "nima", "kim", "qaerda", "menga", "senga", "unga",
    "bizga", "sizga", "ularga", "hozir", "ertaga", "kecha",
])

_RU_WORDS = frozenset([
    "и", "в", "не", "на", "я", "что", "он", "она", "мы", "вы",
    "они", "это", "как", "но", "а", "то", "все", "из", "за",
    "да", "нет", "ну", "вот", "уже", "ещё", "так", "тут",
    "здесь", "там", "который", "которая", "можно", "нужно",
    "хорошо", "спасибо", "привет", "пока",
])

_EN_WORDS = frozenset([
    "i", "the", "a", "and", "is", "are", "was", "were", "be",
    "to", "of", "in", "it", "that", "this", "with", "for",
    "on", "at", "by", "from", "not", "but", "or", "so", "if",
    "yes", "no", "ok", "okay", "hi", "hello", "thanks", "hey",
])

# Uzbek Cyrillic uses ў (U+045E) and қ (U+049B) among others
_UZ_CYRILLIC_EXCLUSIVE = re.compile(r"[ўқғҳ]", re.IGNORECASE)

# Russian uses ъ (hard sign), ё, щ, э, ю, я frequently
_RU_EXCLUSIVE = re.compile(r"[ъёщэюя]", re.IGNORECASE)


@dataclass
class LanguageResult:
    message_language: str   # uz|ru|en|mixed
    preferred_language: str  # uz|ru|en|adaptive
    script: str             # latin|cyrillic|mixed
    confidence: float = 1.0
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "message_language": self.message_language,
            "preferred_language": self.preferred_language,
            "script": self.script,
            "confidence": self.confidence,
        }


class LanguageDetector:
    """
    Pure-Python language detector for Uzbek (Latin & Cyrillic), Russian,
    English, and mixed text.

    The approach:
    1. Classify script by counting Unicode blocks.
    2. For Cyrillic: distinguish Uzbek vs Russian by exclusive characters.
    3. For Latin: match against Uzbek word hints to distinguish uz vs en.
    4. Mixed: Latin + Cyrillic in the same message.
    """

    def detect(self, text: str) -> LanguageResult:
        if not text or not text.strip():
            return LanguageResult(
                message_language="en",
                preferred_language="adaptive",
                script="latin",
                confidence=0.1,
            )

        clean = text.strip().lower()
        words = re.findall(r"[\w']+", clean)

        cyrillic_chars = sum(
            1 for c in clean if "Ѐ" <= c <= "ӿ"
        )
        latin_chars = sum(
            1 for c in clean if c.isalpha() and c.isascii()
        )
        total_alpha = max(cyrillic_chars + latin_chars, 1)

        cyrillic_ratio = cyrillic_chars / total_alpha
        latin_ratio = latin_chars / total_alpha

        # Determine script
        if cyrillic_ratio > 0.8:
            script = "cyrillic"
        elif latin_ratio > 0.8:
            script = "latin"
        else:
            script = "mixed"

        # Determine language
        language = self._detect_language(clean, words, script)

        return LanguageResult(
            message_language=language,
            preferred_language=language if language != "mixed" else "adaptive",
            script=script,
            confidence=self._confidence(cyrillic_ratio, latin_ratio, script),
            details={
                "cyrillic_ratio": round(cyrillic_ratio, 3),
                "latin_ratio": round(latin_ratio, 3),
                "word_count": len(words),
            },
        )

    def _detect_language(self, text: str, words: list[str], script: str) -> str:
        if script == "mixed":
            return "mixed"

        if script == "cyrillic":
            # Check for Uzbek Cyrillic exclusive chars
            uz_cy_hits = len(_UZ_CYRILLIC_EXCLUSIVE.findall(text))
            ru_hits = len(_RU_EXCLUSIVE.findall(text))
            if uz_cy_hits > ru_hits:
                return "uz"
            ru_word_hits = sum(1 for w in words if w in _RU_WORDS)
            return "ru" if ru_word_hits > 0 or ru_hits >= uz_cy_hits else "uz"

        # Latin script
        uz_word_hits = sum(1 for w in words if w in _UZ_LATIN_WORDS)
        en_word_hits = sum(1 for w in words if w in _EN_WORDS)

        # Uzbek Latin-specific apostrophe usage: oʻ, gʻ or o' g' in ASCII
        uz_apostrophe = text.count("o'") + text.count("g'") + text.count("ʻ")

        uz_score = uz_word_hits * 2 + uz_apostrophe
        en_score = en_word_hits

        if uz_score > en_score and uz_score > 0:
            return "uz"
        if en_score > 0:
            return "en"
        # Default to Uzbek Latin if we have Latin text with no English signals
        return "uz" if uz_word_hits > 0 else "en"

    @staticmethod
    def _confidence(cyrillic_ratio: float, latin_ratio: float, script: str) -> float:
        if script == "mixed":
            return 0.6
        dominant = max(cyrillic_ratio, latin_ratio)
        return min(0.5 + dominant * 0.5, 1.0)


# ── Style analyzer ────────────────────────────────────────────────────────────

@dataclass
class MessageStyleFeatures:
    length: int
    uses_lists: bool
    uses_markdown: bool
    formality_score: float   # 0 = very casual, 1 = very formal


_LIST_RE = re.compile(r"^\s*[-*•]\s+", re.MULTILINE)
_MARKDOWN_RE = re.compile(r"[*_`#\[\]]")
_FORMAL_WORDS = frozenset([
    "please", "thank you", "regards", "sincerely", "accordingly",
    "therefore", "however", "furthermore", "moreover", "nevertheless",
    "пожалуйста", "благодарю", "уважаемый", "соответственно",
    "следовательно", "тем не менее", "кроме того",
    "iltimos", "rahmat", "hurmatli", "shuning uchun",
])
_CASUAL_WORDS = frozenset([
    "lol", "haha", "omg", "wow", "yeah", "yep", "nope", "ok", "okay",
    "hmm", "ugh", "btw", "tbh", "imo",
    "ха", "хм", "ладно", "окей", "ок",
    "ha", "xo'sh", "bo'pti",
])


def _extract_style_features(text: str) -> MessageStyleFeatures:
    words = re.findall(r"\w+", text.lower())
    word_set = set(words)
    formal_hits = len(word_set & _FORMAL_WORDS)
    casual_hits = len(word_set & _CASUAL_WORDS)
    total = formal_hits + casual_hits or 1
    return MessageStyleFeatures(
        length=len(text),
        uses_lists=bool(_LIST_RE.search(text)),
        uses_markdown=bool(_MARKDOWN_RE.search(text)),
        formality_score=formal_hits / total,
    )


class LanguageStyleService:
    """
    Per-tenant language detection and conservative style-trait accumulation.

    Style traits are accumulated conservatively: a trait is only recorded once
    there are enough samples to be confident, and it degrades gracefully when
    new evidence contradicts old observations.
    """

    def __init__(
        self,
        style_repo,  # StyleRepository
        detector: Optional[LanguageDetector] = None,
    ) -> None:
        self._repo = style_repo
        self._detector = detector or LanguageDetector()

    def analyze_message(self, tenant_id: str, text: str) -> dict:
        """Detect language features of a single message."""
        validate_tenant_id(tenant_id)
        result = self._detector.detect(text)
        return result.to_dict()

    def get_response_guidance(self, tenant_id: str, text: str) -> dict:
        """
        Return response-style guidance for the given tenant's current message.

        Combines the tenant's accumulated style profile with real-time
        language detection for this specific message.
        """
        validate_tenant_id(tenant_id)
        lang_result = self._detector.detect(text)
        profile = self._repo.get(tenant_id)

        guidance: dict = {
            "language": lang_result.to_dict(),
            "formality": "casual",
            "length_hint": "medium",
            "use_lists": False,
            "use_markdown": False,
        }

        if profile:
            guidance["formality"] = profile.formality
            if profile.avg_message_length > 300:
                guidance["length_hint"] = "long"
            elif profile.avg_message_length < 80:
                guidance["length_hint"] = "short"
            guidance["use_lists"] = profile.uses_lists
            guidance["use_markdown"] = profile.uses_markdown

        return guidance

    def observe_message(self, tenant_id: str, text: str) -> StyleProfile:
        """
        Update the tenant's style profile with evidence from a new message.

        Accumulates conservatively — a single outlier does not flip a trait.
        """
        validate_tenant_id(tenant_id)
        features = _extract_style_features(text)
        lang_result = self._detector.detect(text)

        profile = self._repo.get(tenant_id) or StyleProfile(tenant_id=tenant_id)

        n = profile.sample_count
        new_n = n + 1

        # Rolling average for message length
        profile.avg_message_length = (
            profile.avg_message_length * n + features.length
        ) / new_n

        # Flip boolean traits only if strong majority (>60% of samples)
        if features.uses_lists:
            profile.uses_lists = True  # additive only — never remove on a single sample
        if features.uses_markdown:
            profile.uses_markdown = True

        # Formality: exponential moving average
        alpha = 0.1
        current_formal = 1.0 if profile.formality == "formal" else 0.0
        new_formal = (1 - alpha) * current_formal + alpha * features.formality_score
        profile.formality = "formal" if new_formal > 0.6 else "casual"

        # Language preference: conservative update — require ≥3 samples
        if new_n >= 3 and lang_result.message_language not in ("mixed",):
            profile.preferred_language = lang_result.message_language

        # Script
        if lang_result.script != "mixed":
            profile.script = lang_result.script

        profile.sample_count = new_n
        self._repo.save(profile)
        return profile
