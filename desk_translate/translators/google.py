"""Google Translate free web endpoint provider."""

from __future__ import annotations

import requests

from .base import BaseTranslator, TranslationResult, WordEntry, is_single_word


class GoogleTranslator(BaseTranslator):
    provider_id = "google"
    provider_name = "Google 翻译"
    description = "Google 免费翻译源，支持句子翻译与单词词性释义"

    API_URL = "https://translate.googleapis.com/translate_a/single"

    def translate(
        self,
        text: str,
        source_lang: str = "auto",
        target_lang: str = "zh-CN",
        timeout: int = 8,
    ) -> TranslationResult:
        params = [
            ("client", "gtx"),
            ("sl", source_lang),
            ("tl", target_lang),
            ("hl", "zh-CN"),
            ("dt", "t"),   # translation
            ("dt", "bd"),  # dictionary
            ("dt", "rm"),  # phonetic / transliteration
            ("dj", "1"),   # structured JSON object
            ("q", text),
        ]
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        }

        resp = requests.get(self.API_URL, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()

        sentences = data.get("sentences") or []
        translated_parts: list[str] = []
        phonetic = ""
        for item in sentences:
            if "trans" in item:
                translated_parts.append(item["trans"])
            if not phonetic and item.get("src_translit"):
                phonetic = item["src_translit"]

        translated_text = "".join(translated_parts).strip()
        detected_lang = data.get("src", source_lang)

        word_entries: list[WordEntry] = []
        for entry in data.get("dict") or []:
            pos = entry.get("pos", "")
            terms = entry.get("terms") or []
            if terms:
                word_entries.append(
                    WordEntry(
                        part_of_speech=pos,
                        definitions=[", ".join(terms[:8])],
                        source="Google 词典",
                    )
                )

        return TranslationResult(
            source_text=text,
            translated_text=translated_text,
            provider_id=self.provider_id,
            provider_name=self.provider_name,
            detected_lang=detected_lang,
            target_lang=target_lang,
            is_word=is_single_word(text),
            phonetic=phonetic,
            word_entries=word_entries,
        )
