"""OpenAI-compatible LLM translator for general, minority, and ancient texts."""

from __future__ import annotations

import json
import re
from typing import Callable

import requests

from ..config import LLMModelProfile
from .base import (
    BaseTranslator,
    TranslationResult,
    WordEntry,
    detect_unconventional_or_ancient,
    is_single_word,
)


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_object(content: str) -> dict | None:
    text = content.strip()
    m = _JSON_BLOCK_RE.search(text)
    if m:
        text = m.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


class LLMTranslator(BaseTranslator):
    """Translates via any user-selected OpenAI-compatible LLM model.

    Excels at ancient scripts (Latin, Classical Chinese, Ancient Greek, Sanskrit,
    Egyptian Hieroglyphs, Cuneiform) and minority/indigenous languages (Quechua,
    Nahuatl, Tibetan, etc.), returning structured IPA phonetics, ancient readings,
    word-level glosses, and cultural notes.
    """

    provider_id = "llm"
    provider_name = "大模型翻译 (LLM)"
    description = "自选大模型（DeepSeek / GPT / Gemini / Qwen / Ollama），擅长古文字、小语种与复杂语境"

    def __init__(self, profile_getter: Callable[[], LLMModelProfile]) -> None:
        self._profile_getter = profile_getter

    def translate(
        self,
        text: str,
        source_lang: str = "auto",
        target_lang: str = "zh-CN",
        timeout: int = 20,
    ) -> TranslationResult:
        profile = self._profile_getter()
        if profile.requires_key and not profile.api_key.strip():
            return TranslationResult(
                source_text=text,
                provider_id=self.provider_id,
                provider_name=f"LLM · {profile.name}",
                target_lang=target_lang,
                is_word=is_single_word(text),
                error=(
                    f"尚未配置「{profile.name}」的 API Key。"
                    "请点击右上角 ⚙ 设置 → 大模型配置填入 Key，或切换为本地 Ollama 模型。"
                ),
            )

        is_word = is_single_word(text)
        is_unconv, unconv_desc, _ = detect_unconventional_or_ancient(text, source_lang)

        system_prompt = (
            "你是一位精通现代语言、汉语文字训诂、世界小语种（如克丘亚语、纳瓦特尔语、希腊语、德语、日语、韩语等）"
            "以及古文字与古典文献（如古汉语/文言文、拉丁语、古希腊语、梵语、古埃及圣书体、楔形文字等）的语言学与翻译专家。\n"
            "请严格只返回一个合法的 JSON 对象（不要输出额外解释），字段如下：\n"
            "{\n"
            '  "translated_text": "准确、自然的译文（若为古汉语/文言文，给出流畅的现代白话译文；若为单个汉字或汉语词语，给出核心译文或简明释义）",\n'
            '  "detected_lang": "识别出的源语言名称（例如：现代汉语、古汉语、德语、克丘亚语、古典纳瓦特尔语、古典拉丁语）",\n'
            '  "is_ancient": true或false,\n'
            '  "phonetic": "主音标或读音（外语用 IPA；汉字/汉语词条请给出带声调的现代汉语拼音，多音字用 / 分隔；古汉语可附中古音参考）",\n'
            '  "phonetics": [{"label": "标注类型（如 汉语拼音 / IPA / 古典拉丁音 / 中古音拟音 / 罗马音）", "value": "具体音标或读音"}],\n'
            '  "reading_guide": "简明发音提示（如多音字辨析、重音、特殊辅音/声调、通假字或古音读法说明；无则空字符串）",\n'
            '  "word_entries": [{"pos": "词性或读音分项", "definitions": ["释义1", "释义2"], "examples": ["简短例句或组词（可选）"], "synonyms": ["近义词（可选）"], "source": "若依据权威词典/古籍如《现代汉语词典》《说文解字》《康熙字典》等请注明书名，否则空字符串"}],\n'
            '  "cultural_notes": "简要语法、词源、字形结构或古文重点字词注释（1-3句，无则空字符串）"\n'
            "}"
        )

        lang_hint = f"用户指定源语言：{source_lang}" if source_lang != "auto" else "源语言：自动识别"
        mode_hint = (
            "当前为单个汉字或词汇，请务必给出准确读音/音标、分项词语释义，并在 source 中注明参考词典或典籍来源（如无特定来源留空）。"
            if is_word
            else "当前为短语/句子/段落。"
        )
        extra_hint = f"系统检测特征：{unconv_desc}。" if is_unconv else ""

        user_prompt = (
            f"{lang_hint}\n"
            f"目标语言：{target_lang}\n"
            f"{mode_hint} {extra_hint}\n"
            f"待翻译原文：\n{text}"
        )

        endpoint = profile.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if profile.api_key.strip():
            headers["Authorization"] = f"Bearer {profile.api_key.strip()}"

        payload = {
            "model": profile.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        raw_content = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""

        parsed = _extract_json_object(raw_content)
        if not parsed:
            return TranslationResult(
                source_text=text,
                translated_text=raw_content,
                provider_id=self.provider_id,
                provider_name=f"LLM · {profile.model}",
                detected_lang=source_lang,
                target_lang=target_lang,
                is_word=is_word,
                is_ancient=is_unconv,
            )

        phonetics_list: list[tuple[str, str]] = []
        for item in parsed.get("phonetics") or []:
            if isinstance(item, dict) and item.get("value"):
                phonetics_list.append(
                    (str(item.get("label") or "音标"), str(item["value"]))
                )

        word_entries: list[WordEntry] = []
        for entry in parsed.get("word_entries") or []:
            if not isinstance(entry, dict):
                continue
            defs = [str(d) for d in (entry.get("definitions") or []) if d]
            exs = [str(e) for e in (entry.get("examples") or []) if e]
            syns = [str(s) for s in (entry.get("synonyms") or []) if s]
            raw_src = str(entry.get("source") or "").strip()
            entry_source = (
                f"大模型 ({profile.model} · 参考 {raw_src})"
                if raw_src
                else f"大模型 ({profile.model})"
            )
            if defs:
                word_entries.append(
                    WordEntry(
                        part_of_speech=str(entry.get("pos") or ""),
                        definitions=defs,
                        examples=exs,
                        synonyms=syns,
                        source=entry_source,
                    )
                )

        return TranslationResult(
            source_text=text,
            translated_text=str(parsed.get("translated_text") or raw_content).strip(),
            provider_id=self.provider_id,
            provider_name=f"LLM · {profile.model}",
            detected_lang=str(parsed.get("detected_lang") or source_lang),
            target_lang=target_lang,
            is_word=is_word,
            is_ancient=bool(parsed.get("is_ancient") or is_unconv),
            phonetic=str(parsed.get("phonetic") or ""),
            phonetics_list=phonetics_list,
            reading_guide=str(parsed.get("reading_guide") or ""),
            cultural_notes=str(parsed.get("cultural_notes") or ""),
            word_entries=word_entries,
        )
