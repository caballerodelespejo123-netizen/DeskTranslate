"""Translation manager coordinating providers, Hanzi/multilingual lexicons, phonetics, and LLM routing."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from ..config import AppConfig
from .base import (
    BaseTranslator,
    TranslationResult,
    WordEntry,
    detect_unconventional_or_ancient,
    guess_source_lang,
    is_english_word,
    is_hanzi_word,
    is_single_word,
    resolve_target_lang,
)
from .bing import BingTranslator
from .dictionary import FreeDictionaryClient
from .google import GoogleTranslator
from .llm import LLMTranslator
from .mymemory import MyMemoryTranslator
from .phonetics_local import estimate_offline_ipa
from .wiktionary import WiktionaryClient
from .youdao_dict import YoudaoDictClient


# Languages supported by TTS fallback (Youdao Voice / Google TTS / spd-say)
_TTS_SUPPORTED_LANGS = {
    "en": "en",
    "de": "de",
    "ko": "ko",
    "ja": "ja",
    "el": "el",
    "grc": "el",
    "la": "la",
    "fr": "fr",
    "es": "es",
    "ru": "ru",
    "ar": "ar",
    "zh-CN": "zh-CN",
    "zh-TW": "zh-TW",
    "zh": "zh-CN",
    "zh-Hans": "zh-CN",
    "zh-Hant": "zh-TW",
    "lzh": "zh-CN",
    "sa": "hi",
    "cy": "cy",
    "ga": "ga",
    "eu": "eu",
    "mi": "mi",
    "qu": "es",
    "nah": "es",
}


class _DaemonCall:
    """Lightweight daemon-thread async call that never leaks non-daemon ThreadPoolExecutor workers."""

    def __init__(self, fn: Callable[..., Any], *args: Any) -> None:
        self._done = threading.Event()
        self._value: Any = None
        self._error: Exception | None = None
        self._thread = threading.Thread(
            target=self._run,
            args=(fn, args),
            daemon=True,
            name="DeskTranslateLookup",
        )
        self._thread.start()

    def _run(self, fn: Callable[..., Any], args: tuple[Any, ...]) -> None:
        try:
            self._value = fn(*args)
        except Exception as exc:
            self._error = exc
        finally:
            self._done.set()

    def wait(self, timeout: float | None = None, raise_error: bool = False) -> Any:
        if not self._done.wait(timeout):
            return None
        if raise_error and self._error is not None:
            raise self._error
        return self._value


def _append_unique_entries(
    target: list[WordEntry],
    incoming: list[WordEntry],
    fallback_source: str = "",
) -> None:
    seen = {
        (e.source, e.part_of_speech, tuple(e.definitions))
        for e in target
    }
    for entry in incoming:
        if not entry.definitions:
            continue
        if not entry.source and fallback_source:
            entry = WordEntry(
                part_of_speech=entry.part_of_speech,
                definitions=list(entry.definitions),
                examples=list(entry.examples),
                synonyms=list(entry.synonyms),
                source=fallback_source,
                source_url=entry.source_url,
            )
        key = (entry.source, entry.part_of_speech, tuple(entry.definitions))
        if key not in seen:
            target.append(entry)
            seen.add(key)


class TranslationManager:
    """Manages translation sources, Hanzi/multilingual dictionaries, phonetics, and LLM routing."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self._config = config or AppConfig()
        self._providers: dict[str, BaseTranslator] = {}
        self._dictionary = FreeDictionaryClient()
        self._wiktionary = WiktionaryClient()
        self._youdao_dict = YoudaoDictClient()
        for provider in (
            GoogleTranslator(),
            BingTranslator(),
            MyMemoryTranslator(),
            LLMTranslator(lambda: self._config.get_active_llm_profile()),
        ):
            self.register(provider)

    def update_config(self, config: AppConfig) -> None:
        self._config = config

    def register(self, provider: BaseTranslator) -> None:
        self._providers[provider.provider_id] = provider

    def list_providers(self) -> list[BaseTranslator]:
        return list(self._providers.values())

    def get_provider(self, provider_id: str) -> BaseTranslator:
        return self._providers.get(provider_id) or self._providers["google"]

    def _build_tts_audio_entry(
        self,
        text: str,
        lang_code: str,
    ) -> tuple[str, str] | None:
        if len(text) > 180:
            return None
        code = _TTS_SUPPORTED_LANGS.get(lang_code, "en")
        label = "汉语朗读" if code in ("zh-CN", "zh-TW") else f"语音朗读 ({code})"
        return (label, f"tts:{code}:{text}")

    def translate(
        self,
        text: str,
        provider_id: str = "google",
        source_lang: str = "auto",
        target_lang: str = "auto",
        enable_word_dict: bool = True,
        enable_wiktionary: bool = True,
        auto_llm_for_unconventional: bool = True,
        timeout: int = 12,
    ) -> TranslationResult:
        cleaned = text.strip()
        if not cleaned:
            return TranslationResult(
                source_text="",
                translated_text="",
                provider_id=provider_id,
                error="没有可翻译的内容",
            )

        is_word = is_single_word(cleaned)
        is_hanzi = is_hanzi_word(cleaned)
        is_unconv, unconv_desc, hint_lang = detect_unconventional_or_ancient(
            cleaned, source_lang
        )
        effective_target = resolve_target_lang(cleaned, target_lang, source_lang=source_lang)

        used_llm_fallback = False
        hint_message = ""
        active_provider_id = provider_id

        # Auto-route ancient / minority / unconventional text to LLM if configured
        if (
            is_unconv
            and auto_llm_for_unconventional
            and provider_id != "llm"
        ):
            if self._config.has_configured_llm():
                active_provider_id = "llm"
                used_llm_fallback = True
            else:
                hint_message = (
                    f"检测到「{unconv_desc}」内容，在「⚙ 设置 → 大模型」中配置 API Key 或本地 Ollama 后，"
                    "可自动调用大模型获得更精准的古文/小语种释义与拟音。"
                )

        provider = self.get_provider(active_provider_id)
        lang_hint = hint_lang if hint_lang != "auto" else guess_source_lang(cleaned)
        is_zh_word = lang_hint in ("zh-CN", "zh-TW", "zh", "lzh") or (
            lang_hint == "auto" and is_hanzi
        )

        is_en_candidate = (
            is_english_word(cleaned)
            and source_lang in ("auto", "en")
            and lang_hint in ("auto", "en")
        )
        want_en_dict = enable_word_dict and is_en_candidate and active_provider_id != "llm"
        want_wiktionary = enable_wiktionary and is_word
        want_zh_wiktionary = enable_wiktionary and is_word and (
            is_zh_word or effective_target in ("zh-CN", "zh-TW")
        )
        want_youdao = enable_word_dict and is_word

        effective_source_for_provider = source_lang
        if active_provider_id in ("google", "bing", "mymemory") and source_lang in (
            "lzh", "txg", "zkt", "mnc", "xng", "otk", "sog", "oui", "xto",
            "vi-nom", "kaw", "ett", "grc", "gmy", "lab", "pi", "pra", "xkh",
            "sa-sidd", "ae", "egy", "cop", "gez", "xmr", "sux", "akk", "aii",
            "elx", "peo", "hit", "uga", "phn", "hbo", "syc", "arc-nbat", "xsa",
            "ang", "enm", "fro", "gmh", "non", "got", "cu", "sga", "myn", "nah",
        ):
            effective_source_for_provider = "auto"

        try:
            trans_call = _DaemonCall(
                provider.translate,
                cleaned,
                effective_source_for_provider,
                effective_target,
                timeout,
            )
            youdao_call = (
                _DaemonCall(self._youdao_dict.lookup, cleaned, lang_hint, min(timeout, 4))
                if want_youdao
                else None
            )
            en_dict_call = (
                _DaemonCall(self._dictionary.lookup, cleaned, min(timeout, 4))
                if want_en_dict
                else None
            )
            zh_wikt_call = (
                _DaemonCall(self._wiktionary.lookup_zh, cleaned, lang_hint, min(timeout, 4))
                if want_zh_wiktionary
                else None
            )
            wikt_call = (
                _DaemonCall(self._wiktionary.lookup, cleaned, lang_hint, min(timeout, 4))
                if want_wiktionary
                else None
            )

            result = trans_call.wait(timeout=max(timeout + 2, 6), raise_error=True)
            if result is None:
                raise TimeoutError("翻译请求超时")

            # Bound enrichment wait so slow/blocked dictionary hosts never stall translation display
            enrich_deadline = time.monotonic() + 3.2

            def _safe_wait(call: _DaemonCall | None):
                if call is None:
                    return None
                rem = max(0.0, enrich_deadline - time.monotonic())
                return call.wait(timeout=rem, raise_error=False)

            yd = _safe_wait(youdao_call)
            enrichment = _safe_wait(en_dict_call)
            zh_wikt = _safe_wait(zh_wikt_call)
            wikt = _safe_wait(wikt_call)

            # Collect provider's own dictionary entries (e.g. Google 词典 or LLM)
            provider_entries = list(result.word_entries)
            merged_entries: list[WordEntry] = []

            def _is_duplicate_phonetic(lbl: str, val: str) -> bool:
                norm = val.replace(" ", "").lower()
                for ex_lbl, ex_val in result.phonetics_list:
                    ex_norm = ex_val.replace(" ", "").lower()
                    if norm == ex_norm:
                        return True
                    # Skip single-reading pinyin if already included in a polyphone list
                    if lbl == "汉语拼音" and ex_lbl == "汉语拼音":
                        parts = {p.strip().replace(" ", "").lower() for p in ex_val.split("/")}
                        if norm in parts:
                            return True
                return False

            def merge_phonetics_and_audio(
                phonetics: list[tuple[str, str]],
                audios: list[tuple[str, str]],
                prefer_primary: bool = False,
            ) -> None:
                for lbl, val in phonetics:
                    if not _is_duplicate_phonetic(lbl, val):
                        result.phonetics_list.append((lbl, val))
                if phonetics and (prefer_primary or not result.phonetic):
                    result.phonetic = phonetics[0][1]

                existing_urls = {u for _, u in result.audio_urls}
                for lbl, url in audios:
                    if url not in existing_urls:
                        result.audio_urls.append((lbl, url))
                        existing_urls.add(url)
                if audios and not result.audio_url:
                    result.audio_url = audios[0][1]

            resolved_src_lang = (
                source_lang
                if source_lang != "auto"
                else (result.detected_lang or lang_hint)
            )
            is_resolved_en = is_english_word(cleaned) and resolved_src_lang in ("", "auto", "en")

            # 1. Merge Youdao Dict (《现代汉语规范词典》, US/UK IPA, JP/KR/FR/DE lexicons)
            if yd:
                has_hanzi_py = any(lbl == "汉语拼音" for lbl, _ in yd.phonetics)
                has_ja_kana = any(lbl == "日语假名" for lbl, _ in yd.phonetics)
                merge_phonetics_and_audio(
                    yd.phonetics,
                    yd.audio_urls,
                    prefer_primary=(
                        active_provider_id != "llm"
                        and ((is_zh_word and has_hanzi_py) or (resolved_src_lang == "ja" and has_ja_kana))
                    ),
                )
                if yd.reading_guide and not result.reading_guide:
                    result.reading_guide = yd.reading_guide
                    result.reading_guide_source = yd.reading_guide_source

            # 2. Merge zh.wiktionary (Chinese Hanzi pinyin/zhuyin/IPA + Chinese definitions)
            if zh_wikt:
                has_zh_py = any(lbl == "汉语拼音" for lbl, _ in zh_wikt.phonetics)
                already_has_py = any(lbl == "汉语拼音" for lbl, _ in result.phonetics_list)
                merge_phonetics_and_audio(
                    zh_wikt.phonetics,
                    zh_wikt.audio_urls,
                    prefer_primary=(
                        is_zh_word and has_zh_py and active_provider_id != "llm" and not already_has_py
                    ),
                )

            # 3. Merge Free Dictionary enrichment (English definitions/examples — English words only)
            if enrichment and is_resolved_en:
                if enrichment.phonetic and not result.phonetic:
                    result.phonetic = enrichment.phonetic
                if enrichment.audio_url and not any(
                    u == enrichment.audio_url for _, u in result.audio_urls
                ):
                    result.audio_urls.append(("英语词典发音", enrichment.audio_url))
                    if not result.audio_url:
                        result.audio_url = enrichment.audio_url
                if enrichment.entries:
                    result.english_entries = enrichment.entries

            # 4. Merge en.wiktionary multilingual IPA, Wikimedia native audio & definitions
            if wikt:
                merge_phonetics_and_audio(wikt.phonetics, wikt.audio_urls, prefer_primary=False)

            # 5. Assemble multi-source sourced WordEntry list in clear authority order
            if active_provider_id == "llm":
                _append_unique_entries(merged_entries, provider_entries, result.provider_name)
            if yd and yd.word_entries:
                _append_unique_entries(merged_entries, yd.word_entries, "有道词典")
            if zh_wikt and zh_wikt.entries:
                _append_unique_entries(merged_entries, zh_wikt.entries, zh_wikt.source)
            if active_provider_id != "llm" and provider_entries:
                _append_unique_entries(merged_entries, provider_entries, result.provider_name)
            if wikt and wikt.entries:
                if is_resolved_en:
                    if not result.english_entries:
                        result.english_entries = wikt.entries
                else:
                    # For non-English words (French/German/Korean/Japanese/rare Hanzi), include Wiktionary definitions
                    _append_unique_entries(merged_entries, wikt.entries, wikt.source)

            result.word_entries = merged_entries

            # 6. Offline rule-based IPA fallback for regular orthographies
            #    (Latin, Greek, Ancient Greek, German, Korean, Japanese Kana, Quechua, Nahuatl)
            if not result.phonetic and not result.phonetics_list:
                est = estimate_offline_ipa(cleaned, resolved_src_lang)
                if est:
                    result.phonetic = est[1]
                    result.phonetics_list.append(est)

            # 7. Always attach playable TTS fallback (Youdao Voice -> Google TTS -> spd-say)
            tts_entry = self._build_tts_audio_entry(cleaned, resolved_src_lang)
            if tts_entry and not any(u == tts_entry[1] for _, u in result.audio_urls):
                result.audio_urls.append(tts_entry)
                if not result.audio_url:
                    result.audio_url = tts_entry[1]

            result.is_word = is_word
            result.is_ancient = result.is_ancient or is_unconv
            result.used_llm_fallback = used_llm_fallback
            if hint_message and not result.hint_message:
                result.hint_message = hint_message
            return result
        except Exception as exc:
            return TranslationResult(
                source_text=cleaned,
                provider_id=provider.provider_id,
                provider_name=provider.provider_name,
                target_lang=effective_target,
                is_word=is_word,
                is_ancient=is_unconv,
                error=f"{provider.provider_name} 请求失败：{exc}",
            )
