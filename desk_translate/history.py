"""Persistent translation history and starred vocabulary book."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .platform_utils import get_config_dir


@dataclass
class HistoryRecord:
    """A single saved translation or vocabulary item."""

    source_text: str
    translated_text: str
    phonetic: str = ""
    detected_lang: str = ""
    target_lang: str = ""
    provider_name: str = ""
    is_word: bool = False
    is_ancient: bool = False
    timestamp: float = 0.0
    starred: bool = False


class HistoryStore:
    """Manages recent translation history and starred vocabulary book."""

    MAX_HISTORY = 120

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_config_dir() / "history.json")
        self._records: list[HistoryRecord] = []
        self.load()

    def load(self) -> None:
        if not self._path.exists():
            self._records = []
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            valid = {f.name for f in HistoryRecord.__dataclass_fields__.values()}
            self._records = [
                HistoryRecord(**{k: v for k, v in item.items() if k in valid})
                for item in raw
                if isinstance(item, dict) and item.get("source_text")
            ]
        except Exception:
            self._records = []

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps([asdict(r) for r in self._records], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add(self, record: HistoryRecord) -> HistoryRecord:
        record.timestamp = record.timestamp or time.time()
        # Preserve starred state if same source text already exists
        was_starred = False
        remaining: list[HistoryRecord] = []
        for item in self._records:
            if item.source_text.strip().lower() == record.source_text.strip().lower():
                was_starred = was_starred or item.starred
            else:
                remaining.append(item)
        record.starred = record.starred or was_starred
        self._records = [record, *remaining]

        # Keep all starred items plus up to MAX_HISTORY recent unstarred items
        starred = [r for r in self._records if r.starred]
        unstarred = [r for r in self._records if not r.starred][: self.MAX_HISTORY]
        merged = sorted(starred + unstarred, key=lambda r: r.timestamp, reverse=True)
        self._records = merged
        self.save()
        return record

    def is_starred(self, source_text: str) -> bool:
        key = source_text.strip().lower()
        return any(r.starred and r.source_text.strip().lower() == key for r in self._records)

    def toggle_star(self, source_text: str) -> bool:
        key = source_text.strip().lower()
        new_state = False
        for item in self._records:
            if item.source_text.strip().lower() == key:
                item.starred = not item.starred
                new_state = item.starred
                break
        self.save()
        return new_state

    def delete(self, source_text: str) -> None:
        key = source_text.strip().lower()
        self._records = [r for r in self._records if r.source_text.strip().lower() != key]
        self.save()

    def clear_unstarred(self) -> None:
        self._records = [r for r in self._records if r.starred]
        self.save()

    def list_records(self, starred_only: bool = False, query: str = "") -> list[HistoryRecord]:
        q = query.strip().lower()
        items = [r for r in self._records if (not starred_only or r.starred)]
        if q:
            items = [
                r
                for r in items
                if q in r.source_text.lower()
                or q in r.translated_text.lower()
                or q in r.phonetic.lower()
            ]
        return items

    def export_markdown(self, starred_only: bool = True) -> str:
        items = self.list_records(starred_only=starred_only)
        title = "# DeskTranslate 生词本" if starred_only else "# DeskTranslate 翻译历史"
        lines = [title, ""]
        for r in items:
            ph = f" `{r.phonetic}`" if r.phonetic else ""
            lang = f" ({r.detected_lang} → {r.target_lang})" if r.detected_lang else ""
            lines.append(f"- **{r.source_text}**{ph}{lang}：{r.translated_text}")
        return "\n".join(lines) + "\n"
