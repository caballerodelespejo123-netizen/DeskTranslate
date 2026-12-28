"""Free Dictionary API enrichment for single English words."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote

import requests

from .base import WordEntry


@dataclass
class DictionaryEnrichment:
    phonetic: str = ""
    audio_url: str = ""
    entries: list[WordEntry] = field(default_factory=list)


class FreeDictionaryClient:
    """Fetches IPA phonetics, audio pronunciation, definitions, and examples."""

    API_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"

    def lookup(self, word: str, timeout: int = 5) -> DictionaryEnrichment | None:
        cleaned = word.strip().lower()
        if not cleaned:
            return None
        try:
            resp = requests.get(
                self.API_URL.format(word=quote(cleaned)),
                timeout=timeout,
            )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            if not isinstance(payload, list) or not payload:
                return None
        except Exception:
            return None

        first = payload[0]
        phonetic = first.get("phonetic") or ""
        audio_url = ""
        for item in first.get("phonetics") or []:
            if not phonetic and item.get("text"):
                phonetic = item["text"]
            if not audio_url and item.get("audio"):
                audio_url = item["audio"]

        raw_sources = first.get("sourceUrls") or []
        source_url = str(raw_sources[0]).strip() if raw_sources else ""
        source_label = "Free Dictionary API (Wiktionary)" if "wiktionary.org" in source_url else "Free Dictionary API"

        entries: list[WordEntry] = []
        for meaning in first.get("meanings") or []:
            pos = meaning.get("partOfSpeech") or ""
            defs: list[str] = []
            examples: list[str] = []
            synonyms: list[str] = list(meaning.get("synonyms") or [])[:6]
            for d in (meaning.get("definitions") or [])[:3]:
                if d.get("definition"):
                    defs.append(d["definition"])
                if d.get("example") and len(examples) < 2:
                    examples.append(d["example"])
            if defs:
                entries.append(
                    WordEntry(
                        part_of_speech=pos,
                        definitions=defs,
                        examples=examples,
                        synonyms=synonyms,
                        source=source_label,
                        source_url=source_url,
                    )
                )

        return DictionaryEnrichment(
            phonetic=phonetic,
            audio_url=audio_url,
            entries=entries,
        )
