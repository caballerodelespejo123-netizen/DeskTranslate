"""Youdao Dictionary phonetic, audio & multi-lexicon client with explicit source attribution.

Parses authoritative dictionaries returned by dict.youdao.com/jsonapi_s:
- newhh: 《现代汉语规范词典》 (Hanzi/Chinese polyphone pinyin, variants, usage notes, senses & examples)
- ec / ce: 有道英汉 / 汉英词典
- newjc: 有道日汉词典 (Kana reading, pitch accent, romaji, senses & examples)
- kc: 现代韩中中韩词典
- fc: 现代法汉汉法词典
- multle: 有道多语词典 (German, Spanish, Russian, etc.)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote

import requests

from .base import WordEntry, is_hanzi_word


_XML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_tags(text: str) -> str:
    return _XML_TAG_RE.sub("", text or "").strip()


def _matches_query(candidate: str | None, query: str) -> bool:
    """Guard against Youdao returning an unrelated English fallback entry for rare CJK."""
    if not candidate:
        return True
    c = candidate.strip().lower()
    q = query.strip().lower()
    return c == q or c.replace(" ", "") == q.replace(" ", "")


@dataclass
class YoudaoDictData:
    phonetics: list[tuple[str, str]] = field(default_factory=list)
    audio_urls: list[tuple[str, str]] = field(default_factory=list)
    word_entries: list[WordEntry] = field(default_factory=list)
    reading_guide: str = ""
    reading_guide_source: str = ""


class YoudaoDictClient:
    """Fetches phonetics, pronunciations, and sourced definitions from dict.youdao.com."""

    API_URL = "https://dict.youdao.com/jsonapi_s"
    VOICE_URL = "https://dict.youdao.com/dictvoice"
    RESULT_URL = "https://dict.youdao.com/result"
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
        le_map = {"ja": "jap", "ko": "ko", "fr": "fr", "de": "de", "es": "es", "ru": "ru", "en": "en"}
        le_code = le_map.get(lang_hint, "")
        if le_code:
            params["le"] = le_code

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
        reading_guide = ""
        reading_guide_source = ""

        is_zh_query = (lang_hint in ("zh-CN", "zh-TW", "zh", "lzh")) or (
            lang_hint in ("", "auto") and is_hanzi_word(cleaned)
        )
        page_lang = "ja" if le_code == "jap" else (le_code or "en")
        default_url = f"{self.RESULT_URL}?word={quote(cleaned)}&lang={page_lang}"

        def add_phonetic(label: str, value: str) -> None:
            val = value.strip()
            if val and not any(v == val for _, v in phonetics):
                phonetics.append((label, val))

        def add_audio(label: str, url: str) -> None:
            if url and not any(u == url for _, u in audio_urls):
                audio_urls.append((label, url))

        # 1. newhh: 《现代汉语规范词典》 — authoritative Chinese character & word readings/definitions
        newhh = data.get("newhh")
        if isinstance(newhh, dict):
            data_list = newhh.get("dataList") or []
            if isinstance(data_list, list) and data_list:
                raw_src = ((newhh.get("source") or {}).get("name") or "《现代汉语规范词典》").strip()
                hh_source = raw_src if "有道" in raw_src else f"{raw_src}（有道词典）"
                pinyins: list[str] = []
                variants: list[str] = []
                notes: list[str] = []

                for item in data_list:
                    if not isinstance(item, dict):
                        continue
                    py = str(item.get("pinyin") or "").strip()
                    if py and py not in pinyins:
                        pinyins.append(py)
                    for var in item.get("variant") or []:
                        v_str = str(var).strip()
                        if v_str and v_str != cleaned and v_str not in variants:
                            variants.append(v_str)
                    note_txt = _strip_tags(str(item.get("note") or ""))
                    if note_txt and note_txt not in notes:
                        notes.append(note_txt)

                if pinyins:
                    add_phonetic("汉语拼音", " / ".join(pinyins))

                guide_parts: list[str] = []
                if variants:
                    guide_parts.append(f"繁体/异体：{' / '.join(variants)}")
                if notes:
                    guide_parts.append(notes[0])
                if guide_parts:
                    reading_guide = "；".join(guide_parts)
                    reading_guide_source = hh_source

                multi_reading = len(data_list) > 1
                per_reading_limit = 3 if multi_reading else 5
                for item in data_list[:4]:
                    if not isinstance(item, dict):
                        continue
                    item_py = str(item.get("pinyin") or "").strip()
                    for sense in (item.get("sense") or [])[:per_reading_limit]:
                        if not isinstance(sense, dict):
                            continue
                        defs = [
                            _strip_tags(str(d))
                            for d in (sense.get("def") or [])
                            if _strip_tags(str(d))
                        ]
                        if not defs:
                            continue
                        cat = str(sense.get("cat") or item.get("cat") or "").strip()
                        style = str(sense.get("style") or item.get("style") or "").strip()
                        pos_parts = []
                        if multi_reading and item_py:
                            pos_parts.append(item_py)
                        if cat:
                            pos_parts.append(cat)
                        if style:
                            pos_parts.append("书面" if style == "文" else style)
                        pos_label = " · ".join(pos_parts) or "释义"

                        raw_examples = sense.get("examples") or []
                        clean_examples = [
                            _strip_tags(str(ex))
                            for ex in raw_examples[:3]
                            if _strip_tags(str(ex))
                        ]
                        examples = [" · ".join(clean_examples)] if clean_examples else []
                        word_entries.append(
                            WordEntry(
                                part_of_speech=pos_label,
                                definitions=defs,
                                examples=examples,
                                source=hh_source,
                                source_url=default_url,
                            )
                        )

        # 2. simple.word (US/UK IPA, Chinese pinyin, or multilingual voice)
        simple_sec = data.get("simple") or {}
        simple_query = simple_sec.get("query") if isinstance(simple_sec, dict) else None
        simple_words = simple_sec.get("word") or [] if isinstance(simple_sec, dict) else []
        if isinstance(simple_words, list) and simple_words and _matches_query(simple_query, cleaned):
            sw = simple_words[0] or {}
            if _matches_query(sw.get("return-phrase"), cleaned):
                us = (sw.get("usphone") or "").strip()
                uk = (sw.get("ukphone") or "").strip()
                ph = (sw.get("phone") or "").strip()
                if not is_zh_query:
                    if us:
                        add_phonetic("美式 IPA", f"/{us.strip('/')}/")
                        add_audio("美式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=2")
                    if uk:
                        add_phonetic("英式 IPA", f"/{uk.strip('/')}/")
                        add_audio("英式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=1")
                if ph and (is_zh_query or (not us and not uk)):
                    if is_zh_query:
                        add_phonetic("汉语拼音", ph)
                    else:
                        add_phonetic("音标/读音", f"/{ph.strip('/')}/")

        # 3. ec (English-Chinese dictionary — skip for Chinese queries or mismatched return-phrase)
        ec = data.get("ec")
        if isinstance(ec, dict) and not is_zh_query:
            ec_src = ((ec.get("source") or {}).get("name") or "有道词典").strip()
            ec_word = ec.get("word")
            if isinstance(ec_word, list) and ec_word:
                ec_word = ec_word[0]
            if isinstance(ec_word, dict) and _matches_query(ec_word.get("return-phrase"), cleaned):
                if not phonetics:
                    us = (ec_word.get("usphone") or "").strip()
                    uk = (ec_word.get("ukphone") or "").strip()
                    if us:
                        add_phonetic("美式 IPA", f"/{us.strip('/')}/")
                        add_audio("美式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=2")
                    if uk:
                        add_phonetic("英式 IPA", f"/{uk.strip('/')}/")
                        add_audio("英式发音", f"{self.VOICE_URL}?audio={quote(cleaned)}&type=1")
                for tr in ec_word.get("trs") or []:
                    pos = (tr.get("pos") or "").strip()
                    tran = (tr.get("tran") or "").strip()
                    if tran:
                        word_entries.append(
                            WordEntry(
                                part_of_speech=pos,
                                definitions=[tran],
                                source=ec_src,
                                source_url=default_url,
                            )
                        )

        # 4. newjc (Japanese-Chinese dictionary)
        newjc = data.get("newjc")
        if isinstance(newjc, dict) and isinstance(newjc.get("word"), dict):
            jc_word = newjc["word"]
            jc_src = ((jc_word.get("source") or {}).get("name") or "有道日汉词典").strip()
            head = jc_word.get("head") or {}
            if isinstance(head, dict):
                pjm = str(head.get("pjm") or "").strip()
                tone = str(head.get("tone") or "").strip()
                rs = str(head.get("rs") or "").strip()
                if pjm:
                    add_phonetic("日语假名", f"{pjm}{tone}" if tone else pjm)
                if rs:
                    add_phonetic("日语罗马音", rs)
            for sense in (jc_word.get("sense") or [])[:4]:
                if not isinstance(sense, dict):
                    continue
                pos = str(sense.get("cx") or "").strip()
                defs: list[str] = []
                exs: list[str] = []
                for phr in (sense.get("phrList") or [])[:3]:
                    if not isinstance(phr, dict):
                        continue
                    zh_def = _strip_tags(str(phr.get("jmsy") or ""))
                    if zh_def and zh_def not in defs:
                        defs.append(zh_def)
                    lj_list = phr.get("lj") or []
                    lj_t_list = phr.get("ljT") or []
                    if lj_list and not exs:
                        ex_jp = _strip_tags(str(lj_list[0]))
                        ex_zh = _strip_tags(str(lj_t_list[0])) if lj_t_list else ""
                        if ex_jp:
                            exs.append(f"{ex_jp} ({ex_zh})" if ex_zh else ex_jp)
                if defs:
                    word_entries.append(
                        WordEntry(
                            part_of_speech=pos,
                            definitions=defs,
                            examples=exs,
                            source=jc_src,
                            source_url=default_url,
                        )
                    )

        # 5. kc (Korean-Chinese) & fc (French-Chinese)
        for sec_key, fallback_src, voice_label in (
            ("kc", "现代韩中中韩词典", "韩语发音"),
            ("fc", "现代法汉汉法词典", "法语发音"),
        ):
            sec = data.get(sec_key)
            if not isinstance(sec, dict):
                continue
            sec_src = ((sec.get("source") or {}).get("name") or fallback_src).strip()
            words_list = sec.get("word") or []
            if isinstance(words_list, dict):
                words_list = [words_list]
            for w_obj in words_list[:2]:
                if not isinstance(w_obj, dict):
                    continue
                ph = str(w_obj.get("phone") or "").strip()
                if ph:
                    add_phonetic("音标 IPA", f"/{ph.strip('/')}/")
                speech = str(w_obj.get("speech") or "").strip()
                if speech:
                    add_audio(voice_label, f"{self.VOICE_URL}?audio={speech}")
                for tr_group in (w_obj.get("trs") or [])[:4]:
                    if not isinstance(tr_group, dict):
                        continue
                    pos = str(tr_group.get("pos") or "").strip()
                    defs: list[str] = []
                    for tr_item in (tr_group.get("tr") or [])[:4]:
                        if not isinstance(tr_item, dict):
                            continue
                        l_items = (tr_item.get("l") or {}).get("i") or []
                        if isinstance(l_items, str):
                            l_items = [l_items]
                        for d_txt in l_items:
                            clean_d = _strip_tags(str(d_txt))
                            if clean_d and clean_d not in defs:
                                defs.append(clean_d)
                    if defs:
                        word_entries.append(
                            WordEntry(
                                part_of_speech=pos,
                                definitions=defs,
                                source=sec_src,
                                source_url=default_url,
                            )
                        )

        # 6. multle (German / Spanish / Russian multilingual dictionary)
        multle = data.get("multle")
        if isinstance(multle, dict):
            m_words = multle.get("word") or []
            if isinstance(m_words, dict):
                m_words = [m_words]
            for w_obj in m_words[:2]:
                if not isinstance(w_obj, dict):
                    continue
                for tr_group in (w_obj.get("trs") or [])[:4]:
                    if not isinstance(tr_group, dict):
                        continue
                    defs: list[str] = []
                    for tr_item in (tr_group.get("tr") or [])[:3]:
                        if not isinstance(tr_item, dict):
                            continue
                        l_items = (tr_item.get("l") or {}).get("i") or []
                        if isinstance(l_items, str):
                            l_items = [l_items]
                        for d_txt in l_items:
                            clean_d = _strip_tags(str(d_txt)).replace("\n", " ").strip()
                            if clean_d and clean_d not in defs:
                                defs.append(clean_d)
                    if defs:
                        word_entries.append(
                            WordEntry(
                                part_of_speech="释义",
                                definitions=defs,
                                source="有道多语词典",
                                source_url=default_url,
                            )
                        )

        # 7. ce (Chinese-English pinyin & fallback bilingual glosses)
        ce = data.get("ce")
        if isinstance(ce, dict):
            ce_src = ((ce.get("source") or {}).get("name") or "有道词典").strip()
            ce_word = ce.get("word")
            if isinstance(ce_word, list) and ce_word:
                ce_word = ce_word[0]
            if isinstance(ce_word, dict):
                ph = (ce_word.get("phone") or "").strip()
                if ph:
                    add_phonetic("汉语拼音", ph)
                if not word_entries:
                    ce_glosses: list[str] = []
                    for tr in (ce_word.get("trs") or [])[:4]:
                        if not isinstance(tr, dict):
                            continue
                        en_txt = str(tr.get("#text") or "").strip()
                        if en_txt and en_txt not in ce_glosses:
                            ce_glosses.append(en_txt)
                    if ce_glosses:
                        word_entries.append(
                            WordEntry(
                                part_of_speech="英译",
                                definitions=["; ".join(ce_glosses)],
                                source=f"{ce_src}（汉英）",
                                source_url=default_url,
                            )
                        )

        if not phonetics and not audio_urls and not word_entries and not reading_guide:
            return None

        return YoudaoDictData(
            phonetics=phonetics,
            audio_urls=audio_urls,
            word_entries=word_entries,
            reading_guide=reading_guide,
            reading_guide_source=reading_guide_source,
        )
