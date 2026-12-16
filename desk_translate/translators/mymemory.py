"""MyMemory free public translation provider."""

from __future__ import annotations

import requests

from .base import BaseTranslator, TranslationResult, guess_source_lang, is_single_word


class MyMemoryTranslator(BaseTranslator):
    provider_id = "mymemory"
    provider_name = "MyMemory 翻译"
    description = "公开免费翻译源，适合作为备用翻译引擎"

    API_URL = "https://api.mymemory.translated.net/get"

    def translate(
        self,
        text: str,
        source_lang: str = "auto",
        target_lang: str = "zh-CN",
        timeout: int = 8,
    ) -> TranslationResult:
        effective_source = guess_source_lang(text) if source_lang == "auto" else source_lang
        if effective_source.lower() == target_lang.lower():
            return TranslationResult(
                source_text=text,
                translated_text=text,
                provider_id=self.provider_id,
                provider_name=self.provider_name,
                detected_lang=effective_source,
                target_lang=target_lang,
                is_word=is_single_word(text),
            )

        resp = requests.get(
            self.API_URL,
            params={"q": text, "langpair": f"{effective_source}|{target_lang}"},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()

        response_data = data.get("responseData") or {}
        translated_text = (response_data.get("translatedText") or "").strip()

        alternatives: list[str] = []
        for match in data.get("matches") or []:
            cand = (match.get("translation") or "").strip()
            if cand and cand != translated_text and cand not in alternatives:
                alternatives.append(cand)
            if len(alternatives) >= 3:
                break

        return TranslationResult(
            source_text=text,
            translated_text=translated_text,
            provider_id=self.provider_id,
            provider_name=self.provider_name,
            detected_lang=effective_source,
            target_lang=target_lang,
            is_word=is_single_word(text),
            alternatives=alternatives,
        )
