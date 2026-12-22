"""Multilingual Wiktionary phonetic & audio pronunciation client.

Uses en.wiktionary.org MediaWiki rendered HTML (prop=text) so that Lua-computed
IPA templates ({{de-IPA}}, {{ko-IPA}}, {{ja-pron}}, {{el-IPA}}, {{grc-IPA}},
{{la-IPA}}, {{qu-IPA}}, {{nci-IPA}}, {{zh-pron}}, etc.) are all fully resolved.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

import requests


_LANG_CODE_TO_SECTION: dict[str, list[str]] = {
    "en": ["English"],
    "de": ["German"],
    "ko": ["Korean"],
    "ja": ["Japanese"],
    "el": ["Greek"],
    "grc": ["Ancient_Greek", "Ancient Greek", "Greek"],
    "la": ["Latin"],
    "zh-CN": ["Chinese", "Mandarin"],
    "zh-TW": ["Chinese", "Mandarin"],
    "lzh": ["Chinese", "Classical_Chinese", "Classical Chinese"],
    "qu": ["Quechua", "Cusco_Quechua", "Ayacucho_Quechua"],
    "nah": ["Classical_Nahuatl", "Central_Nahuatl", "Nahuatl"],
    "sa": ["Sanskrit"],
    "pi": ["Pali"],
    "pra": ["Prakrit", "Sanskrit"],
    "xkh": ["Gandhari", "Prakrit"],
    "sa-sidd": ["Sanskrit"],
    "ae": ["Avestan"],
    "txg": ["Tangut"],
    "zkt": ["Khitan"],
    "mnc": ["Manchu"],
    "xng": ["Middle_Mongol", "Chinese"],
    "otk": ["Old_Turkic", "Old Turkic"],
    "sog": ["Sogdian"],
    "oui": ["Old_Uyghur", "Old Uyghur"],
    "xto": ["Tocharian_A", "Tocharian_B", "Tocharian"],
    "vi-nom": ["Vietnamese"],
    "kaw": ["Old_Javanese", "Old Javanese"],
    "cop": ["Coptic"],
    "gez": ["Ge'ez"],
    "xmr": ["Meroitic"],
    "sux": ["Sumerian"],
    "akk": ["Akkadian"],
    "aii": ["Assyrian_Neo-Aramaic", "Assyrian Neo-Aramaic", "Classical_Syriac"],
    "elx": ["Elamite"],
    "peo": ["Old_Persian", "Old Persian"],
    "hit": ["Hittite"],
    "uga": ["Ugaritic"],
    "phn": ["Phoenician"],
    "hbo": ["Hebrew", "Biblical_Hebrew"],
    "syc": ["Classical_Syriac", "Aramaic"],
    "arc-nbat": ["Aramaic"],
    "xsa": ["Sabaean", "Old_South_Arabian"],
    "ett": ["Etruscan"],
    "enm": ["Middle_English", "Middle English"],
    "fro": ["Old_French", "Old French"],
    "gmh": ["Middle_High_German", "Middle High German"],
    "got": ["Gothic"],
    "cu": ["Old_Church_Slavonic", "Old Church Slavonic"],
    "sga": ["Old_Irish", "Old Irish"],
    "gmy": ["Mycenaean_Greek", "Mycenaean Greek"],
    "lab": ["Minoan"],
    "myn": ["Classic_Mayan", "Yucatec_Maya"],
    "fr": ["French"],
    "es": ["Spanish"],
    "ru": ["Russian"],
    "ar": ["Arabic"],
    "bo": ["Tibetan"],
    "mn": ["Mongolian"],
    "eu": ["Basque"],
    "ga": ["Irish"],
    "cy": ["Welsh"],
    "mi": ["Maori", "Māori"],
    "haw": ["Hawaiian"],
    "ang": ["Old_English", "Old English"],
    "non": ["Old_Norse", "Old Norse"],
}

# Match MediaWiki h2 language headers (both modern <h2 id="..."> and legacy mw-headline)
_H2_SPLIT_RE = re.compile(
    r"<h2([^>]*)>(.*?)</h2>",
    re.IGNORECASE | re.DOTALL,
)
_ID_ATTR_RE = re.compile(r'id="([^"]+)"', re.IGNORECASE)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_IPA_SPAN_RE = re.compile(
    r"<span[^>]*class=\"[^\"]*\bIPA\b[^\"]*\"[^>]*>(.*?)</span>",
    re.IGNORECASE | re.DOTALL,
)
_AUDIO_SRC_RE = re.compile(
    r"<source[^>]*src=\"(https?:)?(//upload\.wikimedia\.org/[^\"]+\.(?:ogg|mp3|wav))\"",
    re.IGNORECASE,
)


@dataclass
class WiktionaryPhonetics:
    """Extracted phonetic transcriptions and Wikimedia audio URLs."""

    language_section: str = ""
    phonetics: list[tuple[str, str]] = field(default_factory=list)
    audio_urls: list[tuple[str, str]] = field(default_factory=list)


def _clean_html_text(raw: str) -> str:
    text = _TAG_STRIP_RE.sub("", raw)
    return html.unescape(text).strip()


def _split_html_sections(html_doc: str) -> list[tuple[str, str]]:
    matches = list(_H2_SPLIT_RE.finditer(html_doc))
    sections: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        attrs = m.group(1) or ""
        inner = m.group(2) or ""
        id_m = _ID_ATTR_RE.search(attrs) or _ID_ATTR_RE.search(inner)
        sec_id = id_m.group(1).strip() if id_m else ""
        sec_title = _clean_html_text(inner)
        # Remove trailing "[edit]"
        sec_title = re.sub(r"\[edit\]$", "", sec_title).strip()
        name = sec_title or sec_id
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(html_doc)
        if name:
            sections.append((name, html_doc[start:end]))
    return sections


def _extract_ipas(section_name: str, body_html: str) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in _IPA_SPAN_RE.finditer(body_html):
        ipa = _clean_html_text(m.group(1))
        if not ipa or len(ipa) > 80:
            continue
        if ipa not in seen:
            seen.add(ipa)
            results.append((f"{section_name} IPA", ipa))
        if len(results) >= 4:
            break
    return results


def _extract_audios(section_name: str, body_html: str) -> list[tuple[str, str]]:
    audios: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in _AUDIO_SRC_RE.finditer(body_html):
        scheme = m.group(1) or "https:"
        path = m.group(2)
        url = f"{scheme}{path}" if not path.startswith("http") else path
        if url in seen:
            continue
        seen.add(url)
        audios.append((f"{section_name} 真人发音", url))
        if len(audios) >= 2:
            break
    return audios


class WiktionaryClient:
    """Queries en.wiktionary.org rendered HTML for IPA phonetics and native audio."""

    API_URL = "https://en.wiktionary.org/w/api.php"
    HEADERS = {
        "User-Agent": "DeskTranslate/1.2 (https://github.com/local/desk-translate; desktop helper)"
    }

    def lookup(
        self,
        word: str,
        lang_hint: str = "",
        timeout: int = 5,
    ) -> WiktionaryPhonetics | None:
        cleaned = word.strip()
        if not cleaned:
            return None

        html_doc = self._fetch_html(cleaned, timeout)
        if not html_doc and cleaned != cleaned.lower():
            html_doc = self._fetch_html(cleaned.lower(), timeout)
        if not html_doc:
            return None

        sections = _split_html_sections(html_doc)
        if not sections:
            return None

        preferred_names = _LANG_CODE_TO_SECTION.get(lang_hint, [])
        ordered: list[tuple[str, str]] = []
        if preferred_names:
            for name, body in sections:
                norm = name.replace(" ", "_").lower()
                if any(p.replace(" ", "_").lower() in norm for p in preferred_names):
                    ordered.append((name, body))
        for item in sections:
            if item not in ordered:
                ordered.append(item)

        for sec_name, body in ordered:
            phonetics = _extract_ipas(sec_name, body)
            audios = _extract_audios(sec_name, body)
            if phonetics or audios:
                return WiktionaryPhonetics(
                    language_section=sec_name,
                    phonetics=phonetics,
                    audio_urls=audios,
                )
        return None

    def _fetch_html(self, title: str, timeout: int) -> str:
        try:
            resp = requests.get(
                self.API_URL,
                params={
                    "action": "parse",
                    "page": title,
                    "prop": "text",
                    "redirects": "1",
                    "format": "json",
                },
                headers=self.HEADERS,
                timeout=timeout,
            )
            if resp.status_code != 200:
                return ""
            data = resp.json()
            return ((data.get("parse") or {}).get("text") or {}).get("*", "")
        except Exception:
            return ""
