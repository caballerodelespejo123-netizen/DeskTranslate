"""Translation manager coordinating providers, multilingual phonetics, and LLM routing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from ..config import AppConfig
from .base import (
    BaseTranslator,
    TranslationResult,
    detect_unconventional_or_ancient,
    guess_source_lang,
    is_english_word,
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


class TranslationManager:
    """Manages translation sources, multilingual phonetics, and smart LLM routing."""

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
        return (f"语音朗读 ({code})", f"tts:{code}:{text}")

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
        want_en_dict = enable_word_dict and is_english_word(cleaned) and active_provider_id != "llm"
        want_wiktionary = enable_wiktionary and is_word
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

        lang_hint = hint_lang if hint_lang != "auto" else guess_source_lang(cleaned)

        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                trans_future = pool.submit(
                    provider.translate,
                    cleaned,
                    effective_source_for_provider,
                    effective_target,
                    timeout,
                )
                youdao_future = (
                    pool.submit(self._youdao_dict.lookup, cleaned, lang_hint, min(timeout, 4))
                    if want_youdao
                    else None
                )
                en_dict_future = (
                    pool.submit(self._dictionary.lookup, cleaned, min(timeout, 5))
                    if want_en_dict
                    else None
                )
                wikt_future = (
                    pool.submit(self._wiktionary.lookup, cleaned, lang_hint, min(timeout, 5))
                    if want_wiktionary
                    else None
                )

                result = trans_future.result()

                # 1. Merge Youdao Dict (fast US/UK IPA, Chinese pinyin, audio & bilingual defs)
                if youdao_future is not None:
                    yd = youdao_future.result()
                    if yd:
                        existing_vals = {v for _, v in result.phonetics_list}
                        for lbl, val in yd.phonetics:
                            if val not in existing_vals:
                                result.phonetics_list.append((lbl, val))
                                existing_vals.add(val)
                        if not result.phonetic and yd.phonetics:
                            result.phonetic = yd.phonetics[0][1]
                        existing_urls = {u for _, u in result.audio_urls}
                        for lbl, url in yd.audio_urls:
                            if url not in existing_urls:
                                result.audio_urls.append((lbl, url))
                                existing_urls.add(url)
                        if not result.audio_url and yd.audio_urls:
                            result.audio_url = yd.audio_urls[0][1]
                        if not result.word_entries and yd.word_entries:
                            result.word_entries = yd.word_entries

                # 2. Merge Free Dictionary enrichment (English definitions/examples)
                if en_dict_future is not None:
                    enrichment = en_dict_future.result()
                    if enrichment:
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

                # 3. Merge Wiktionary multilingual IPA & Wikimedia native audio
                if wikt_future is not None:
                    wikt = wikt_future.result()
                    if wikt:
                        existing_vals = {v for _, v in result.phonetics_list}
                        for lbl, val in wikt.phonetics:
                            if val not in existing_vals:
                                result.phonetics_list.append((lbl, val))
                                existing_vals.add(val)
                        if not result.phonetic and wikt.phonetics:
                            result.phonetic = wikt.phonetics[0][1]
                        existing_urls = {u for _, u in result.audio_urls}
                        for lbl, url in wikt.audio_urls:
                            if url not in existing_urls:
                                result.audio_urls.append((lbl, url))
                                existing_urls.add(url)
                        if not result.audio_url and wikt.audio_urls:
                            result.audio_url = wikt.audio_urls[0][1]

            # 4. Offline rule-based IPA fallback for regular orthographies
            #    (Latin, Greek, Ancient Greek, German, Korean, Japanese Kana, Quechua, Nahuatl)
            resolved_src_lang = (
                source_lang
                if source_lang != "auto"
                else (result.detected_lang or lang_hint)
            )
            if not result.phonetic and not result.phonetics_list:
                est = estimate_offline_ipa(cleaned, resolved_src_lang)
                if est:
                    result.phonetic = est[1]
                    result.phonetics_list.append(est)

            # 5. Always attach playable TTS fallback (Youdao Voice -> Google TTS -> spd-say)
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
