"""Multilingual Wiktionary phonetic, audio & definition client (en.wiktionary + zh.wiktionary).

Uses MediaWiki rendered HTML (prop=text) so that Lua-computed IPA templates
({{de-IPA}}, {{ko-IPA}}, {{ja-pron}}, {{el-IPA}}, {{grc-IPA}}, {{la-IPA}},
{{qu-IPA}}, {{nci-IPA}}, {{zh-pron}}, etc.) and structured POS definitions
are all fully resolved with explicit Wiktionary source attribution.
"""

from __future__ import annotations

import html
from html.parser import HTMLParser
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import requests

from .base import WordEntry


_LANG_CODE_TO_SECTION: dict[str, list[str]] = {
    "en": ["English"],
    "de": ["German"],
    "ko": ["Korean"],
    "ja": ["Japanese"],
    "el": ["Greek"],
    "grc": ["Ancient_Greek", "Ancient Greek", "Greek"],
    "la": ["Latin"],
    "zh-CN": ["Chinese", "Mandarin", "Translingual"],
    "zh-TW": ["Chinese", "Mandarin", "Translingual"],
    "lzh": ["Chinese", "Classical_Chinese", "Classical Chinese", "Translingual"],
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

_LANG_CODE_TO_SECTION_ZH: dict[str, list[str]] = {
    "zh-CN": ["汉语", "漢語", "官话", "官話", "跨语言", "跨語言"],
    "zh-TW": ["汉语", "漢語", "官话", "官話", "跨语言", "跨語言"],
    "lzh": ["汉语", "漢語", "文言", "跨语言", "跨語言"],
    "en": ["英语", "英語"],
    "de": ["德语", "德語"],
    "ja": ["日语", "日語"],
    "ko": ["朝鲜语", "朝鮮語", "韩语", "韓語"],
    "fr": ["法语", "法語"],
    "es": ["西班牙语", "西班牙語"],
    "ru": ["俄语", "俄語"],
    "el": ["希腊语", "希臘語"],
    "grc": ["古希腊语", "古希臘語", "希腊语", "希臘語"],
    "la": ["拉丁语", "拉丁語"],
    "ar": ["阿拉伯语", "阿拉伯語"],
    "sa": ["梵语", "梵語"],
    "qu": ["克丘亚语", "克丘亞語", "奇楚瓦语"],
    "nah": ["纳瓦特尔语", "納瓦特爾語", "古典纳瓦特尔语"],
}

# Match MediaWiki h2 language headers (both modern <h2 id="..."> and legacy mw-headline)
_H2_SPLIT_RE = re.compile(r"<h2([^>]*)>(.*?)</h2>", re.IGNORECASE | re.DOTALL)
_SUBHEAD_SPLIT_RE = re.compile(r"<h([345])([^>]*)>(.*?)</h\1>", re.IGNORECASE | re.DOTALL)
_ID_ATTR_RE = re.compile(r'id="([^"]+)"', re.IGNORECASE)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_IPA_SPAN_RE = re.compile(
    r"<span[^>]*class=\"[^\"]*\bIPA\b[^\"]*\"[^>]*>(.*?)</span>",
    re.IGNORECASE | re.DOTALL,
)
_PINYIN_BLOCK_RE = re.compile(
    r"<span[^>]*class=\"[^\"]*\bpinyin-ts-form-of\b[^\"]*\"[^>]*>(.*?)</span>\s*</dd>",
    re.IGNORECASE | re.DOTALL,
)
_LATN_SPAN_RE = re.compile(
    r"<span[^>]*class=\"[^\"]*\bLatn\b[^\"]*\"[^>]*>(.*?)</span>",
    re.IGNORECASE | re.DOTALL,
)
_BOPO_SPAN_RE = re.compile(
    r"<span[^>]*class=\"[^\"]*\bBopo\b[^\"]*\"[^>]*>(.*?)</span>",
    re.IGNORECASE | re.DOTALL,
)
_AUDIO_SRC_RE = re.compile(
    r"<source[^>]*src=\"(https?:)?(//upload\.wikimedia\.org/[^\"]+\.(?:ogg|mp3|wav))\"",
    re.IGNORECASE,
)

# Recognized POS / definition subheadings in en.wiktionary & zh.wiktionary
_POS_HEADINGS = {
    "noun", "verb", "adjective", "adverb", "pronoun", "preposition",
    "conjunction", "interjection", "particle", "determiner", "numeral",
    "phrase", "proverb", "idiom", "proper noun", "definitions", "han character",
    "kanji", "prefix", "suffix", "classifier", "postposition", "root",
    "释义", "釋義", "名词", "名詞", "动词", "動詞", "形容词", "形容詞",
    "副词", "副詞", "代词", "代詞", "介词", "介詞", "连词", "連詞",
    "叹词", "嘆詞", "量词", "量詞", "助词", "助詞", "数词", "數詞",
    "成语", "成語", "短语", "短語", "汉字", "漢字", "专有名词", "專有名詞",
}


@dataclass
class WiktionaryPhonetics:
    """Extracted phonetic transcriptions, Wikimedia audio URLs, and word definitions."""

    language_section: str = ""
    phonetics: list[tuple[str, str]] = field(default_factory=list)
    audio_urls: list[tuple[str, str]] = field(default_factory=list)
    entries: list[WordEntry] = field(default_factory=list)
    source: str = ""
    source_url: str = ""


def _clean_html_text(raw: str) -> str:
    text = _TAG_STRIP_RE.sub("", raw)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _clean_heading(inner: str) -> str:
    txt = _clean_html_text(inner)
    return re.sub(r"\[(?:edit|编辑|編輯)\]$", "", txt, flags=re.IGNORECASE).strip()


def _split_html_sections(html_doc: str) -> list[tuple[str, str]]:
    matches = list(_H2_SPLIT_RE.finditer(html_doc))
    sections: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        attrs = m.group(1) or ""
        inner = m.group(2) or ""
        id_m = _ID_ATTR_RE.search(attrs) or _ID_ATTR_RE.search(inner)
        sec_id = id_m.group(1).strip() if id_m else ""
        sec_title = _clean_heading(inner)
        name = sec_title or sec_id
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(html_doc)
        if name:
            sections.append((name, html_doc[start:end]))
    return sections


def _extract_hanzi_pronunciations(body_html: str) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    pinyins: list[str] = []
    for m in _PINYIN_BLOCK_RE.finditer(body_html):
        block = m.group(1)
        latns = _LATN_SPAN_RE.findall(block)
        if latns:
            py = _clean_html_text(latns[0])
            # Exclude numbered forms like tao1 if tone-marked exists
            if py and not re.search(r"\d$", py) and py not in pinyins:
                pinyins.append(py)
        else:
            raw_py = _clean_html_text(block).split("(")[0].strip()
            if raw_py and raw_py not in pinyins:
                pinyins.append(raw_py)
        if len(pinyins) >= 5:
            break
    if pinyins:
        results.append(("汉语拼音", " / ".join(pinyins)))

    bopos: list[str] = []
    for m in _BOPO_SPAN_RE.finditer(body_html):
        bp = _clean_html_text(m.group(1))
        if bp and len(bp) <= 16 and bp not in bopos:
            bopos.append(bp)
        if len(bopos) >= 4:
            break
    if bopos:
        results.append(("注音", " / ".join(bopos)))

    return results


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


class _TopLevelOlParser(HTMLParser):
    """Extracts only direct top-level <li> definition text from the first <ol>,
    skipping nested <dl>/<ul>/<ol>/<table>/<blockquote> and citation/example blocks.
    """

    _SKIP_TAGS = frozenset({"dl", "ul", "ol", "table", "blockquote", "style", "script", "sup"})
    _SKIP_CLASS_TOKENS = (
        "h-usage-example",
        "usex",
        "citation",
        "nyms",
        "HQToggle",
        "maintenance-line",
        "reference",
    )

    def __init__(self, max_defs: int = 3) -> None:
        super().__init__(convert_charrefs=True)
        self.max_defs = max_defs
        self.defs: list[str] = []
        self._done = False
        self._in_root_ol = False
        self._in_top_li = False
        self._skip_tag = ""
        self._skip_depth = 0
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._done:
            return
        t = tag.lower()
        if self._skip_depth > 0:
            if t == self._skip_tag:
                self._skip_depth += 1
            return

        if not self._in_root_ol:
            if t == "ol":
                self._in_root_ol = True
            return

        if t == "li" and not self._in_top_li:
            self._in_top_li = True
            self._buf = []
            return

        if self._in_top_li:
            cls = ""
            for k, v in attrs:
                if k.lower() == "class" and v:
                    cls = v
                    break
            if t in self._SKIP_TAGS or (
                cls and any(tok in cls for tok in self._SKIP_CLASS_TOKENS)
            ):
                self._skip_tag = t
                self._skip_depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self._done or not self._in_root_ol:
            return
        t = tag.lower()
        if self._skip_depth > 0:
            if t == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = ""
            return

        if t == "ol":
            self._in_root_ol = False
            self._done = True
            return

        if t == "li" and self._in_top_li:
            self._in_top_li = False
            txt = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            self._buf = []
            if not txt or len(txt) < 2:
                return
            if txt.startswith(("康熙部首", "Kangxi radical", "Unihan")):
                return
            if len(txt) > 160:
                txt = txt[:159].rstrip() + "…"
            if txt not in self.defs:
                self.defs.append(txt)
            if len(self.defs) >= self.max_defs:
                self._done = True

    def handle_data(self, data: str) -> None:
        if self._done or not self._in_top_li or self._skip_depth > 0:
            return
        self._buf.append(data)


def _extract_ol_defs(chunk_html: str, max_defs: int = 3) -> list[str]:
    parser = _TopLevelOlParser(max_defs=max_defs)
    try:
        parser.feed(chunk_html)
        parser.close()
    except Exception:
        return []
    return parser.defs


def _extract_definitions(
    body_html: str,
    source_label: str,
    source_url: str,
    max_entries: int = 3,
) -> list[WordEntry]:
    entries: list[WordEntry] = []
    matches = list(_SUBHEAD_SPLIT_RE.finditer(body_html))
    for i, m in enumerate(matches):
        heading = _clean_heading(m.group(3))
        norm = re.sub(r"\s+\d+$", "", heading).strip().lower()
        if norm not in _POS_HEADINGS:
            continue
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body_html)
        defs = _extract_ol_defs(body_html[start:end], max_defs=3)
        if defs:
            entries.append(
                WordEntry(
                    part_of_speech=heading,
                    definitions=defs,
                    source=source_label,
                    source_url=source_url,
                )
            )
        if len(entries) >= max_entries:
            break
    return entries


class WiktionaryClient:
    """Queries en.wiktionary.org & zh.wiktionary.org for phonetics, audio, and sourced definitions."""

    API_URL = "https://en.wiktionary.org/w/api.php"
    ZH_API_URL = "https://zh.wiktionary.org/w/api.php"
    HEADERS = {
        "User-Agent": "DeskTranslate/1.3 (https://github.com/local/desk-translate; desktop helper)"
    }

    def lookup(
        self,
        word: str,
        lang_hint: str = "",
        timeout: int = 5,
    ) -> WiktionaryPhonetics | None:
        return self._lookup_host(
            word=word,
            lang_hint=lang_hint,
            timeout=timeout,
            api_url=self.API_URL,
            site_url_base="https://en.wiktionary.org/wiki/",
            source_label="Wiktionary (en.wiktionary.org)",
            section_map=_LANG_CODE_TO_SECTION,
            extra_params={},
        )

    def lookup_zh(
        self,
        word: str,
        lang_hint: str = "",
        timeout: int = 5,
    ) -> WiktionaryPhonetics | None:
        return self._lookup_host(
            word=word,
            lang_hint=lang_hint,
            timeout=timeout,
            api_url=self.ZH_API_URL,
            site_url_base="https://zh.wiktionary.org/wiki/",
            source_label="中文维基词典 (zh.wiktionary.org)",
            section_map=_LANG_CODE_TO_SECTION_ZH,
            extra_params={"variant": "zh-cn"},
        )

    def _lookup_host(
        self,
        word: str,
        lang_hint: str,
        timeout: int,
        api_url: str,
        site_url_base: str,
        source_label: str,
        section_map: dict[str, list[str]],
        extra_params: dict[str, str],
    ) -> WiktionaryPhonetics | None:
        cleaned = word.strip()
        if not cleaned:
            return None

        html_doc = self._fetch_html(api_url, cleaned, timeout, extra_params)
        page_title = cleaned
        if not html_doc and cleaned != cleaned.lower():
            html_doc = self._fetch_html(api_url, cleaned.lower(), timeout, extra_params)
            page_title = cleaned.lower()
        if not html_doc:
            return None

        sections = _split_html_sections(html_doc)
        if not sections:
            return None

        preferred_names = section_map.get(lang_hint, [])
        ordered: list[tuple[str, str]] = []
        if preferred_names:
            # Order by priority in preferred_names (so 漢語/Chinese always precedes 跨語言/Translingual)
            for pref in preferred_names:
                p_norm = pref.replace(" ", "_").lower()
                for name, body in sections:
                    norm = name.replace(" ", "_").lower()
                    if p_norm in norm and (name, body) not in ordered:
                        ordered.append((name, body))
        for item in sections:
            if item not in ordered:
                ordered.append(item)

        source_url = f"{site_url_base}{quote(page_title)}"
        is_zh_lang = lang_hint in ("zh-CN", "zh-TW", "zh", "lzh")
        zh_allowed_norms = {"chinese", "mandarin", "classical_chinese", "translingual", "汉语", "漢語", "官话", "官話", "文言", "跨语言", "跨語言"}

        merged_phonetics: list[tuple[str, str]] = []
        merged_audios: list[tuple[str, str]] = []
        merged_entries: list[WordEntry] = []
        matched_sec = ""

        for sec_name, body in ordered:
            sec_norm = sec_name.replace(" ", "_").lower()
            if is_zh_lang and matched_sec and sec_norm not in zh_allowed_norms:
                break

            sec_phonetics: list[tuple[str, str]] = []
            if is_zh_lang or sec_norm in ("chinese", "mandarin", "汉语", "漢語"):
                sec_phonetics.extend(_extract_hanzi_pronunciations(body))
            sec_phonetics.extend(_extract_ipas(sec_name, body))
            sec_audios = _extract_audios(sec_name, body)
            sec_entries = _extract_definitions(body, source_label, source_url, max_entries=3)

            if sec_phonetics or sec_audios or sec_entries:
                if not matched_sec:
                    matched_sec = sec_name
                seen_ph = {v for _, v in merged_phonetics}
                for lbl, val in sec_phonetics:
                    if val not in seen_ph:
                        merged_phonetics.append((lbl, val))
                        seen_ph.add(val)
                seen_au = {u for _, u in merged_audios}
                for lbl, url in sec_audios:
                    if url not in seen_au:
                        merged_audios.append((lbl, url))
                        seen_au.add(url)
                if not merged_entries and sec_entries:
                    merged_entries.extend(sec_entries)
                # For non-Chinese languages, stop at the first matching language section
                # (never mix IPA/definitions from an unrelated language section).
                if not is_zh_lang:
                    break
                if merged_phonetics and merged_entries:
                    break

        if not merged_phonetics and not merged_audios and not merged_entries:
            return None

        return WiktionaryPhonetics(
            language_section=matched_sec,
            phonetics=merged_phonetics,
            audio_urls=merged_audios,
            entries=merged_entries,
            source=source_label,
            source_url=source_url,
        )

    def _fetch_html(
        self,
        api_url: str,
        title: str,
        timeout: int,
        extra_params: dict[str, str] | None = None,
    ) -> str:
        params = {
            "action": "parse",
            "page": title,
            "prop": "text",
            "redirects": "1",
            "format": "json",
        }
        if extra_params:
            params.update(extra_params)
        try:
            resp = requests.get(
                api_url,
                params=params,
                headers=self.HEADERS,
                timeout=timeout,
            )
            if resp.status_code != 200:
                return ""
            data = resp.json()
            return ((data.get("parse") or {}).get("text") or {}).get("*", "")
        except Exception:
            return ""
