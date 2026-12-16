"""Youdao Dictionary phonetic & audio client (fast and accessible in mainland China)."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote

import requests

from .base import WordEntry


@dataclass
class YoudaoDictData:
    phonetics: list[tuple[str, str]] = field(default_factory=list)
    audio_urls: list[tuple[str, str]] = field(default_factory=list)
    word_entries: list[WordEntry] = field(default_factory=list)


class YoudaoDictClient:
    """Fetches IPA phonetics, pronunciations, and definitions from dict.youdao.com."""

    API_URL = "https://dict.youdao.com/jsonapi_s"
    VOICE_URL = "https://dict.youdao.com/dictvoice"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
    }

    def lookup(self, word: str, lang_hint: str = "", timeout: int = 5) -> YoudaoDictData | None:
        cleaned = word.strip()
        if not cleaned or len(cleaned) > 60:
            return None

        params: dict[str, str] = {
            "doctype": "json",
            "jsonversion": "4",
            "q": cleaned,
        }
        le_map = {"ja": "jap", "ko": "ko", "fr": "fr", "de": "de", "en": "en"}
        if lang_hint in le_map:
            params["le"] = le_map[lang_hint]

        try:
            resp = requests.get(
                self.API_URL,
                params=params,
                headers=self.HEADERS,
                timeout=timeout,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            if not isinstance(data, dict):
                return None
        except Exception:
            return None

        phonetics: list[tuple[str, str]] = []
        audio_urls: list[tuple[str, str]] = []
        word_entries: list[WordEntry] = []

        # 1. simple.word (often contains usphone / ukphone / phone)
        simple_words = (data.get("simple") or {}).get("word") or []
        if isinstance(simple_words, list) and simple_words:
            sw = simple_words[0] or {}
            us = (sw.get("usphone") or "").strip()
            uk = (sw.get("ukphone") or "").strip()
            ph = (sw.get("phone") or "").strip()
            if us:
                phonetics.append(("美式 IPA", f"/{us.strip('/')}/"))
                audio_urls.append(
                    ("美式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=2")
                )
            if uk:
                phonetics.append(("英式 IPA", f"/{uk.strip('/')}/"))
                audio_urls.append(
                    ("英式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=1")
                )
            if ph and not us and not uk:
                phonetics.append(("音标/读音", f"/{ph.strip('/')}/"))

        # 2. ec (English-Chinese dictionary)
        ec_word = (data.get("ec") or {}).get("word")
        if isinstance(ec_word, list) and ec_word:
            ec_word = ec_word[0]
        if isinstance(ec_word, dict):
            if not phonetics:
                us = (ec_word.get("usphone") or "").strip()
                uk = (ec_word.get("ukphone") or "").strip()
                if us:
                    phonetics.append(("美式 IPA", f"/{us.strip('/')}/"))
                    audio_urls.append(
                        ("美式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=2")
                    )
                if uk:
                    phonetics.append(("英式 IPA", f"/{uk.strip('/')}/"))
                    audio_urls.append(
                        ("英式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=1")
                    )
            for tr in ec_word.get("trs") or []:
                pos = (tr.get("pos") or "").strip()
                tran = (tr.get("tran") or "").strip()
                if tran:
                    word_entries.append(WordEntry(part_of_speech=pos, definitions=[tran]))

        # 3. ce / hh (Chinese pinyin)
        ce_word = (data.get("ce") or {}).get("word")
        if isinstance(ce_word, list) and ce_word:
            ce_word = ce_word[0]
        if isinstance(ce_word, dict):
            ph = (ce_word.get("phone") or "").strip()
            if ph and not phonetics:
                phonetics.append(("汉语拼音", ph))

        if not phonetics and not audio_urls and not word_entries:
            return None

        return YoudaoDictData(
            phonetics=phonetics,
            audio_urls=audio_urls,
            word_entries=word_entries,
        )
