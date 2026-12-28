"""Base models, multilingual detection, and ancient script heuristics."""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..config import ANCIENT_LANG_CODES, MINORITY_LANG_CODES


_EN_WORD_RE = re.compile(r"^[A-Za-z]+(?:[-'][A-Za-z]+)*$")
_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
_CJK_WORD_RE = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]{1,4}$")
_JA_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_KO_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")
_GREEK_RE = re.compile(r"[\u0370-\u03ff]")
_POLYTONIC_GREEK_RE = re.compile(r"[\u1f00-\u1fff]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")
_ARABIC_RE = re.compile(r"[\u0600-\u06ff]")
_TIBETAN_RE = re.compile(r"[\u0f00-\u0fff]")
_SENTENCE_PUNCT_RE = re.compile(r"[.?!。？！,，;；:：()（）\[\]【】\"'“”‘’\n\r\t]")

# Ancient script Unicode ranges
_ANCIENT_SCRIPT_RANGES: list[tuple[int, int, str, str]] = [
    # East, Central & South/Southeast Asia ancient scripts
    (0x17000, 0x187FF, "txg", "西夏文 (Tangut)"),
    (0x18800, 0x18AFF, "txg", "西夏文部首 (Tangut Components)"),
    (0x18B00, 0x18CFF, "zkt", "契丹小字 (Khitan Small Script)"),
    (0xA840, 0xA87F, "xng", "八思巴文 (Phags-pa)"),
    (0x10C00, 0x10C4F, "otk", "古突厥文 / 鄂尔浑文 (Old Turkic)"),
    (0x10F00, 0x10F6F, "sog", "粟特文 (Sogdian)"),
    (0x10F70, 0x10FAF, "oui", "回鹘文 (Old Uyghur)"),
    (0x11000, 0x1107F, "pra", "婆罗米文 (Brahmi)"),
    (0x10A00, 0x10A5F, "xkh", "佉卢文 (Kharoshthi)"),
    (0x11580, 0x115FF, "sa-sidd", "悉昙文 (Siddham)"),
    (0x11F00, 0x11F5F, "kaw", "卡维文 (Kawi)"),
    (0x20000, 0x323AF, "lzh", "古汉字 / 喃字 / 生僻古字 (Ancient CJK / Chữ Nôm)"),
    # Near East & Ancient Africa scripts
    (0x13000, 0x1342F, "egy", "古埃及圣书体 (Egyptian Hieroglyphs)"),
    (0x2C80, 0x2CFF, "cop", "科普特文 (Coptic)"),
    (0x1200, 0x137F, "gez", "吉兹字母 / 古埃塞俄比亚文 (Ge'ez)"),
    (0x10980, 0x109FF, "xmr", "麦罗埃文 (Meroitic)"),
    (0x12000, 0x1247F, "akk", "楔形文字 (Cuneiform / Sumerian / Akkadian / Elamite)"),
    (0x103A0, 0x103DF, "peo", "古波斯楔形文字 (Old Persian)"),
    (0x10380, 0x1039F, "uga", "乌加里特字母 (Ugaritic)"),
    (0x10900, 0x1091F, "phn", "腓尼基字母 (Phoenician)"),
    (0x10880, 0x108AF, "arc-nbat", "纳巴泰文 (Nabataean)"),
    (0x10A60, 0x10A7F, "xsa", "古南阿拉伯文 (Old South Arabian)"),
    (0x10840, 0x1085F, "syc", "帝国阿拉姆文 (Imperial Aramaic)"),
    (0x0700, 0x074F, "syc", "古典叙利亚文 / 亚述新阿拉姆文 (Syriac)"),
    (0x10B00, 0x10B3F, "ae", "阿维斯陀文 (Avestan)"),
    # Mediterranean & European ancient scripts
    (0x10000, 0x1007F, "gmy", "线形文字B (Linear B)"),
    (0x10600, 0x1077F, "lab", "线形文字A (Linear A)"),
    (0x1F00, 0x1FFF, "grc", "古希腊语多调正字法 (Ancient Greek)"),
    (0x10300, 0x1032F, "ett", "伊特鲁里亚 / 古意大利字母 (Old Italic / Etruscan)"),
    (0x16A0, 0x16FF, "non", "卢恩古文字 (Runic)"),
    (0x10330, 0x1034F, "got", "哥特古文字 (Gothic)"),
    (0x2C00, 0x2C5F, "cu", "格拉哥里字母 / 古教会斯拉夫语 (Glagolitic)"),
    (0x1680, 0x169F, "sga", "欧甘古文字 / 古爱尔兰语 (Ogham)"),
]

# Classical Chinese heuristic patterns
_CLASSICAL_PHRASES = (
    "子曰", "诗云", "书云", "是以", "何以", "故曰", "夫子", "吾辈",
    "不可不", "未之有", "之谓", "何哉", "岂非", "呜呼", "嗟乎", "盖闻",
    "然则", "虽有", "亦不", "无乃", "诚如", "孰能", "盍", "焉能",
)
_CLASSICAL_ENDINGS = re.compile(r"[矣焉哉乎也兮](?:[，。；！？、]|$)")
_CLASSICAL_PARTICLES = set("之乎者也矣焉哉曰吾汝尔弗毋岂孰盖夫遂乃")
_MODERN_ZH_MARKERS = set("的了吗呢吧啊哦嘛着过这那把被给很真太都就还")


@dataclass
class WordEntry:
    """Dictionary entry grouped by part of speech with explicit source attribution."""

    part_of_speech: str = ""
    definitions: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    synonyms: list[str] = field(default_factory=list)
    source: str = ""
    source_url: str = ""


@dataclass
class TranslationResult:
    """Normalized translation response for sentences, words, and ancient texts."""

    source_text: str
    translated_text: str = ""
    provider_id: str = ""
    provider_name: str = ""
    detected_lang: str = ""
    target_lang: str = ""
    is_word: bool = False
    is_ancient: bool = False
    phonetic: str = ""
    phonetics_list: list[tuple[str, str]] = field(default_factory=list)
    reading_guide: str = ""
    reading_guide_source: str = ""
    cultural_notes: str = ""
    audio_url: str = ""
    audio_urls: list[tuple[str, str]] = field(default_factory=list)
    word_entries: list[WordEntry] = field(default_factory=list)
    english_entries: list[WordEntry] = field(default_factory=list)
    alternatives: list[str] = field(default_factory=list)
    used_llm_fallback: bool = False
    hint_message: str = ""
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def is_single_word(text: str) -> bool:
    """Return True if text looks like a single word in any script."""
    cleaned = text.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return False
    if _CJK_WORD_RE.match(cleaned):
        return True
    # Pure CJK longer than 4 chars is usually a clause/sentence.
    cjk_count = len(_CJK_CHAR_RE.findall(cleaned))
    if cjk_count > 4:
        return False
    if len(cleaned) > 40:
        return False
    # Allow internal hyphens/apostrophes/glottal stops (e.g. well-known, q'omer, ʻōlelo)
    stripped = cleaned.replace("-", "").replace("'", "").replace("’", "").replace("ʻ", "")
    if not stripped:
        return False
    if _SENTENCE_PUNCT_RE.search(stripped):
        return False
    return all(
        unicodedata.category(ch)[0] in ("L", "M")
        for ch in stripped
    )


def is_english_word(text: str) -> bool:
    """Return True if text is a single ASCII English word."""
    cleaned = text.strip()
    return bool(_EN_WORD_RE.match(cleaned) and len(cleaned) <= 40)


def is_hanzi_word(text: str) -> bool:
    """Return True if text consists purely of 1-4 Hanzi characters (CJK Ideographs)."""
    cleaned = text.strip()
    return bool(_CJK_WORD_RE.match(cleaned))


def is_classical_chinese(text: str) -> bool:
    """Heuristic check for Classical Chinese (文言文) passages."""
    cleaned = text.strip()
    cjk_chars = _CJK_CHAR_RE.findall(cleaned)
    if len(cjk_chars) < 4:
        return False
    if any(p in cleaned for p in _CLASSICAL_PHRASES):
        return True
    modern_hits = sum(1 for ch in cjk_chars if ch in _MODERN_ZH_MARKERS)
    classical_hits = sum(1 for ch in cjk_chars if ch in _CLASSICAL_PARTICLES)
    ending_hits = len(_CLASSICAL_ENDINGS.findall(cleaned))
    if modern_hits >= 2 and classical_hits <= modern_hits:
        return False
    return (classical_hits >= 2 and modern_hits == 0) or (ending_hits >= 1 and classical_hits >= 1)


def detect_unconventional_or_ancient(
    text: str,
    source_lang: str = "auto",
) -> tuple[bool, str, str]:
    """Detect whether input is ancient or minority/unconventional text.

    Returns (is_unconventional, description, lang_hint).
    """
    cleaned = text.strip()
    if source_lang in ANCIENT_LANG_CODES:
        return True, f"古文字/古典语言 ({source_lang})", source_lang
    if source_lang in MINORITY_LANG_CODES:
        return True, f"小语种 ({source_lang})", source_lang

    for ch in cleaned:
        cp = ord(ch)
        for lo, hi, code, label in _ANCIENT_SCRIPT_RANGES:
            if lo <= cp <= hi:
                return True, label, code

    if source_lang == "auto" and is_classical_chinese(cleaned):
        return True, "古汉语 / 文言文", "lzh"

    return False, "", source_lang


def guess_source_lang(text: str) -> str:
    """Heuristic language guess for APIs or TTS when source_lang is 'auto'."""
    cleaned = text.strip()
    if not cleaned:
        return "en"
    for ch in cleaned:
        cp = ord(ch)
        for lo, hi, code, _ in _ANCIENT_SCRIPT_RANGES:
            if lo <= cp <= hi:
                return code
    if _JA_KANA_RE.search(cleaned):
        return "ja"
    if _KO_HANGUL_RE.search(cleaned):
        return "ko"
    if _GREEK_RE.search(cleaned):
        return "el"
    if _CYRILLIC_RE.search(cleaned):
        return "ru"
    if _DEVANAGARI_RE.search(cleaned):
        return "sa"
    if _ARABIC_RE.search(cleaned):
        return "ar"
    if _TIBETAN_RE.search(cleaned):
        return "bo"
    cjk_count = len(_CJK_CHAR_RE.findall(cleaned))
    if cjk_count > 0 and cjk_count / max(len(cleaned), 1) >= 0.2:
        return "lzh" if is_classical_chinese(cleaned) else "zh-CN"
    return "en"


def resolve_target_lang(text: str, configured_target: str, source_lang: str = "auto") -> str:
    """Resolve 'auto' target language.

    Classical Chinese -> modern zh-CN; modern Chinese -> en; everything else -> zh-CN.
    """
    if configured_target != "auto":
        return configured_target
    if source_lang == "lzh":
        return "zh-CN"
    guessed = guess_source_lang(text)
    if guessed == "lzh":
        return "zh-CN"
    return "en" if guessed == "zh-CN" else "zh-CN"


class BaseTranslator(ABC):
    """Abstract base class for pluggable translation providers."""

    provider_id: str = ""
    provider_name: str = ""
    description: str = ""

    @abstractmethod
    def translate(
        self,
        text: str,
        source_lang: str = "auto",
        target_lang: str = "zh-CN",
        timeout: int = 10,
    ) -> TranslationResult:
        """Translate text and return a normalized TranslationResult."""
