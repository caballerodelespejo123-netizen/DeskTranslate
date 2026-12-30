"""SQLite-backed translation & vocabulary query database with export and selective cleanup."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ANCIENT_LANG_CODES, MINORITY_LANG_CODES
from .platform_utils import get_config_dir
from .translators.base import guess_source_lang


LANG_CATEGORY_META: list[tuple[str, str]] = [
    ("en", "英语"),
    ("zh", "中文 / 汉字"),
    ("ja", "日语"),
    ("ko", "韩语"),
    ("de", "德语"),
    ("fr", "法语"),
    ("es", "西班牙语"),
    ("ru", "俄语"),
    ("el", "希腊语"),
    ("ar", "阿拉伯语"),
    ("it", "意大利语"),
    ("pt", "葡萄牙语"),
    ("ancient", "古文字 / 古典语"),
    ("minority", "小语种"),
    ("other", "其他语种"),
]
_LANG_CATEGORY_LABELS: dict[str, str] = dict(LANG_CATEGORY_META)
_LANG_CATEGORY_RANK: dict[str, int] = {
    cat_id: idx for idx, (cat_id, _) in enumerate(LANG_CATEGORY_META)
}
_ANCIENT_KEYWORDS = (
    "古", "文言", "拉丁", "梵语", "巴利", "西夏", "契丹", "满文", "女真",
    "八思巴", "突厥", "粟特", "回鹘", "吐火罗", "喃字", "楔形", "圣书",
    "卢恩", "哥特", "科普特", "吉兹", "腓尼基", "赫梯", "线形文字", "玛雅",
    "latin", "classical", "ancient", "sanskrit", "pali", "old english",
    "old norse", "old french", "egyptian", "sumerian", "akkadian",
)
_MINORITY_KEYWORDS = (
    "克丘亚", "纳瓦特尔", "藏语", "蒙古", "巴斯克", "爱尔兰", "威尔士",
    "毛利", "夏威夷", "亚述", "quechua", "nahuatl", "tibetan", "mongolian",
    "basque", "irish", "welsh", "maori", "hawaiian",
)


def classify_record_language(
    detected_lang: str,
    source_text: str = "",
    is_ancient: bool = False,
) -> tuple[str, str]:
    """Normalize any engine language code/name into a clean (category_id, chinese_label) pair."""
    if is_ancient:
        return ("ancient", _LANG_CATEGORY_LABELS["ancient"])

    raw = (detected_lang or "").strip()
    low = raw.lower().replace("_", "-")

    if not raw or low == "auto":
        if source_text.strip():
            guessed = guess_source_lang(source_text.strip())
            if guessed and guessed != "auto":
                return classify_record_language(guessed, source_text="", is_ancient=False)
        return ("other", _LANG_CATEGORY_LABELS["other"])

    if low in ANCIENT_LANG_CODES or any(k in low or k in raw for k in _ANCIENT_KEYWORDS):
        return ("ancient", _LANG_CATEGORY_LABELS["ancient"])
    if low in MINORITY_LANG_CODES or any(k in low or k in raw for k in _MINORITY_KEYWORDS):
        return ("minority", _LANG_CATEGORY_LABELS["minority"])

    if (
        low in ("zh", "zh-cn", "zh-tw", "zh-hans", "zh-hant")
        or low.startswith("zh-")
        or any(k in raw or k in low for k in ("中文", "汉语", "漢語", "简体", "繁体", "chinese", "mandarin"))
    ):
        return ("zh", _LANG_CATEGORY_LABELS["zh"])
    if low == "en" or low.startswith("en-") or "英语" in raw or "english" in low:
        return ("en", _LANG_CATEGORY_LABELS["en"])
    if low in ("ja", "jp", "jpn") or low.startswith("ja-") or "日语" in raw or "日本語" in raw or "japanese" in low:
        return ("ja", _LANG_CATEGORY_LABELS["ja"])
    if low in ("ko", "kr", "kor") or low.startswith("ko-") or "韩语" in raw or "朝鲜语" in raw or "korean" in low:
        return ("ko", _LANG_CATEGORY_LABELS["ko"])
    if low in ("de", "deu", "ger") or low.startswith("de-") or "德语" in raw or "deutsch" in low or "german" in low:
        return ("de", _LANG_CATEGORY_LABELS["de"])
    if low in ("fr", "fra", "fre") or low.startswith("fr-") or "法语" in raw or "français" in low or "french" in low:
        return ("fr", _LANG_CATEGORY_LABELS["fr"])
    if low in ("es", "spa") or low.startswith("es-") or "西班牙语" in raw or "español" in low or "spanish" in low:
        return ("es", _LANG_CATEGORY_LABELS["es"])
    if low in ("ru", "rus") or low.startswith("ru-") or "俄语" in raw or "russian" in low:
        return ("ru", _LANG_CATEGORY_LABELS["ru"])
    if low in ("el", "ell", "gre") or low.startswith("el-") or "希腊语" in raw or "greek" in low:
        return ("el", _LANG_CATEGORY_LABELS["el"])
    if low in ("ar", "ara") or low.startswith("ar-") or "阿拉伯语" in raw or "arabic" in low:
        return ("ar", _LANG_CATEGORY_LABELS["ar"])
    if low in ("it", "ita") or low.startswith("it-") or "意大利语" in raw or "italian" in low:
        return ("it", _LANG_CATEGORY_LABELS["it"])
    if low in ("pt", "por") or low.startswith("pt-") or "葡萄牙语" in raw or "portuguese" in low:
        return ("pt", _LANG_CATEGORY_LABELS["pt"])

    return ("other", _LANG_CATEGORY_LABELS["other"])


@dataclass
class HistoryRecord:
    """A single saved translation or vocabulary lookup record."""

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
    id: int = 0
    query_count: int = 1
    first_queried_at: float = 0.0
    sources: str = ""
    definitions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def lang_category(self) -> str:
        return classify_record_language(
            self.detected_lang,
            source_text=self.source_text,
            is_ancient=self.is_ancient,
        )[0]

    @property
    def lang_category_label(self) -> str:
        return classify_record_language(
            self.detected_lang,
            source_text=self.source_text,
            is_ancient=self.is_ancient,
        )[1]


def _norm_key(source_text: str) -> str:
    return source_text.strip().lower()


def _format_ts(ts: float) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def _format_definitions_plain(definitions: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for item in definitions:
        if not isinstance(item, dict):
            continue
        pos = str(item.get("pos") or item.get("part_of_speech") or "").strip()
        defs_raw = item.get("definitions") or []
        defs = [str(d).strip() for d in defs_raw if str(d).strip()]
        if not defs:
            continue
        src = str(item.get("source") or "").strip()
        head = f"[{pos}] " if pos else ""
        tail = f" ({src})" if src else ""
        parts.append(f"{head}{'；'.join(defs)}{tail}")
    return " | ".join(parts)


class HistoryStore:
    """SQLite database storing all queried words and translations with export & cleanup."""

    def __init__(self, path: Path | None = None) -> None:
        legacy_json: Path | None = None
        if path is None:
            cfg_dir = get_config_dir()
            self._db_path = cfg_dir / "history.db"
            candidate_json = cfg_dir / "history.json"
            if candidate_json.exists():
                legacy_json = candidate_json
        else:
            p = Path(path)
            if p.suffix.lower() == ".json":
                self._db_path = p.with_suffix(".db")
                if p.exists():
                    legacy_json = p
            else:
                self._db_path = p

        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if legacy_json is not None and self.get_stats()["total"] == 0:
            self._migrate_legacy_json(legacy_json)

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            except Exception:
                pass
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS query_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        norm_key TEXT NOT NULL UNIQUE,
                        source_text TEXT NOT NULL,
                        translated_text TEXT NOT NULL DEFAULT '',
                        phonetic TEXT NOT NULL DEFAULT '',
                        detected_lang TEXT NOT NULL DEFAULT '',
                        target_lang TEXT NOT NULL DEFAULT '',
                        provider_name TEXT NOT NULL DEFAULT '',
                        is_word INTEGER NOT NULL DEFAULT 0,
                        is_ancient INTEGER NOT NULL DEFAULT 0,
                        starred INTEGER NOT NULL DEFAULT 0,
                        query_count INTEGER NOT NULL DEFAULT 1,
                        first_queried_at REAL NOT NULL,
                        timestamp REAL NOT NULL,
                        sources TEXT NOT NULL DEFAULT '',
                        definitions_json TEXT NOT NULL DEFAULT '[]'
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_qh_timestamp ON query_history(timestamp DESC)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_qh_starred ON query_history(starred, timestamp DESC)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_qh_is_word ON query_history(is_word, timestamp DESC)"
                )

    def _migrate_legacy_json(self, json_path: Path) -> int:
        try:
            raw = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            return 0
        if not isinstance(raw, list):
            return 0

        imported = 0
        valid = {f.name for f in HistoryRecord.__dataclass_fields__.values()}
        with closing(self._connect()) as conn:
            with conn:
                for item in raw:
                    if not isinstance(item, dict) or not item.get("source_text"):
                        continue
                    rec = HistoryRecord(**{k: v for k, v in item.items() if k in valid})
                    now = rec.timestamp or time.time()
                    first_ts = rec.first_queried_at or now
                    key = _norm_key(rec.source_text)
                    if not key:
                        continue
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO query_history (
                            norm_key, source_text, translated_text, phonetic,
                            detected_lang, target_lang, provider_name,
                            is_word, is_ancient, starred, query_count,
                            first_queried_at, timestamp, sources, definitions_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            key,
                            rec.source_text.strip(),
                            rec.translated_text,
                            rec.phonetic,
                            rec.detected_lang,
                            rec.target_lang,
                            rec.provider_name,
                            1 if rec.is_word else 0,
                            1 if rec.is_ancient else 0,
                            1 if rec.starred else 0,
                            max(1, int(rec.query_count or 1)),
                            first_ts,
                            now,
                            rec.sources,
                            json.dumps(rec.definitions or [], ensure_ascii=False),
                        ),
                    )
                    imported += 1
        return imported

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> HistoryRecord:
        raw_defs = row["definitions_json"] or "[]"
        try:
            parsed_defs = json.loads(raw_defs)
            if not isinstance(parsed_defs, list):
                parsed_defs = []
        except Exception:
            parsed_defs = []
        return HistoryRecord(
            id=int(row["id"]),
            source_text=str(row["source_text"]),
            translated_text=str(row["translated_text"]),
            phonetic=str(row["phonetic"]),
            detected_lang=str(row["detected_lang"]),
            target_lang=str(row["target_lang"]),
            provider_name=str(row["provider_name"]),
            is_word=bool(row["is_word"]),
            is_ancient=bool(row["is_ancient"]),
            timestamp=float(row["timestamp"]),
            starred=bool(row["starred"]),
            query_count=int(row["query_count"]),
            first_queried_at=float(row["first_queried_at"]),
            sources=str(row["sources"]),
            definitions=parsed_defs,
        )

    def add(self, record: HistoryRecord) -> HistoryRecord:
        cleaned_source = record.source_text.strip()
        key = _norm_key(cleaned_source)
        if not key:
            return record

        now = record.timestamp or time.time()
        defs_json = json.dumps(record.definitions or [], ensure_ascii=False)

        with closing(self._connect()) as conn:
            with conn:
                existing = conn.execute(
                    "SELECT id, starred, query_count, first_queried_at, sources, definitions_json "
                    "FROM query_history WHERE norm_key = ?",
                    (key,),
                ).fetchone()
                if existing is not None:
                    new_starred = 1 if (bool(existing["starred"]) or record.starred) else 0
                    new_count = int(existing["query_count"]) + 1
                    first_ts = float(existing["first_queried_at"])
                    # Keep existing rich definitions/sources if the incoming update lacks them
                    final_sources = record.sources or str(existing["sources"] or "")
                    final_defs_json = (
                        defs_json
                        if record.definitions
                        else str(existing["definitions_json"] or "[]")
                    )
                    conn.execute(
                        """
                        UPDATE query_history
                        SET source_text = ?, translated_text = ?, phonetic = ?,
                            detected_lang = ?, target_lang = ?, provider_name = ?,
                            is_word = ?, is_ancient = ?, starred = ?,
                            query_count = ?, timestamp = ?, sources = ?, definitions_json = ?
                        WHERE id = ?
                        """,
                        (
                            cleaned_source,
                            record.translated_text,
                            record.phonetic,
                            record.detected_lang,
                            record.target_lang,
                            record.provider_name,
                            1 if record.is_word else 0,
                            1 if record.is_ancient else 0,
                            new_starred,
                            new_count,
                            now,
                            final_sources,
                            final_defs_json,
                            int(existing["id"]),
                        ),
                    )
                    record.id = int(existing["id"])
                    record.starred = bool(new_starred)
                    record.query_count = new_count
                    record.first_queried_at = first_ts
                    record.timestamp = now
                    record.sources = final_sources
                else:
                    first_ts = record.first_queried_at or now
                    cur = conn.execute(
                        """
                        INSERT INTO query_history (
                            norm_key, source_text, translated_text, phonetic,
                            detected_lang, target_lang, provider_name,
                            is_word, is_ancient, starred, query_count,
                            first_queried_at, timestamp, sources, definitions_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            key,
                            cleaned_source,
                            record.translated_text,
                            record.phonetic,
                            record.detected_lang,
                            record.target_lang,
                            record.provider_name,
                            1 if record.is_word else 0,
                            1 if record.is_ancient else 0,
                            1 if record.starred else 0,
                            max(1, int(record.query_count or 1)),
                            first_ts,
                            now,
                            record.sources,
                            defs_json,
                        ),
                    )
                    record.id = int(cur.lastrowid or 0)
                    record.first_queried_at = first_ts
                    record.timestamp = now
                    record.query_count = max(1, int(record.query_count or 1))
        return record

    def is_starred(self, source_text: str) -> bool:
        key = _norm_key(source_text)
        if not key:
            return False
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT starred FROM query_history WHERE norm_key = ?",
                (key,),
            ).fetchone()
            return bool(row["starred"]) if row is not None else False

    def toggle_star(self, source_text: str) -> bool:
        key = _norm_key(source_text)
        if not key:
            return False
        with closing(self._connect()) as conn:
            with conn:
                row = conn.execute(
                    "SELECT id, starred FROM query_history WHERE norm_key = ?",
                    (key,),
                ).fetchone()
                if row is None:
                    return False
                new_state = 0 if bool(row["starred"]) else 1
                conn.execute(
                    "UPDATE query_history SET starred = ? WHERE id = ?",
                    (new_state, int(row["id"])),
                )
                return bool(new_state)

    def set_starred_many(self, source_texts: list[str], starred: bool) -> int:
        keys = [_norm_key(t) for t in source_texts if _norm_key(t)]
        if not keys:
            return 0
        placeholders = ",".join("?" for _ in keys)
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    f"UPDATE query_history SET starred = ? WHERE norm_key IN ({placeholders})",
                    [1 if starred else 0, *keys],
                )
                return int(cur.rowcount)

    def delete(self, source_text: str) -> int:
        key = _norm_key(source_text)
        if not key:
            return 0
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    "DELETE FROM query_history WHERE norm_key = ?",
                    (key,),
                )
                return int(cur.rowcount)

    def delete_many(self, source_texts: list[str]) -> int:
        """Delete a manually selected batch of records by source_text."""
        keys = [_norm_key(t) for t in source_texts if _norm_key(t)]
        if not keys:
            return 0
        placeholders = ",".join("?" for _ in keys)
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    f"DELETE FROM query_history WHERE norm_key IN ({placeholders})",
                    keys,
                )
                return int(cur.rowcount)

    def delete_by_ids(self, record_ids: list[int]) -> int:
        """Delete a manually selected batch of records by primary key IDs."""
        ids = [int(i) for i in record_ids if int(i) > 0]
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    f"DELETE FROM query_history WHERE id IN ({placeholders})",
                    ids,
                )
                return int(cur.rowcount)

    def clear_unstarred(self) -> int:
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM query_history WHERE starred = 0")
                return int(cur.rowcount)

    def clear_older_than(self, days: int, keep_starred: bool = True) -> int:
        cutoff = time.time() - max(0, days) * 86400.0
        sql = "DELETE FROM query_history WHERE timestamp < ?"
        params: list[Any] = [cutoff]
        if keep_starred:
            sql += " AND starred = 0"
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(sql, params)
                return int(cur.rowcount)

    def clear_all(self) -> int:
        with closing(self._connect()) as conn:
            with conn:
                cur = conn.execute("DELETE FROM query_history")
                return int(cur.rowcount)

    def vacuum(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("VACUUM")

    def get_stats(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN is_word = 1 THEN 1 ELSE 0 END) AS words,
                    SUM(CASE WHEN starred = 1 THEN 1 ELSE 0 END) AS starred,
                    COALESCE(SUM(query_count), 0) AS total_queries
                FROM query_history
                """
            ).fetchone()
            return {
                "total": int(row["total"] or 0),
                "words": int(row["words"] or 0),
                "starred": int(row["starred"] or 0),
                "total_queries": int(row["total_queries"] or 0),
            }

    def list_languages(self) -> list[str]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT DISTINCT detected_lang FROM query_history "
                "WHERE detected_lang != '' ORDER BY detected_lang ASC"
            ).fetchall()
            return [str(r["detected_lang"]) for r in rows]

    def list_language_categories(
        self,
        starred_only: bool = False,
        words_only: bool = False,
    ) -> list[tuple[str, str, int]]:
        """Return [(category_id, label, count), ...] for records in the given scope."""
        clauses: list[str] = []
        if starred_only:
            clauses.append("starred = 1")
        if words_only:
            clauses.append("is_word = 1")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT source_text, detected_lang, is_ancient FROM query_history {where_sql}"

        counts: dict[str, int] = {}
        labels: dict[str, str] = {}
        with closing(self._connect()) as conn:
            for row in conn.execute(sql).fetchall():
                cat_id, cat_label = classify_record_language(
                    str(row["detected_lang"] or ""),
                    source_text=str(row["source_text"] or ""),
                    is_ancient=bool(row["is_ancient"]),
                )
                counts[cat_id] = counts.get(cat_id, 0) + 1
                labels[cat_id] = cat_label

        return [
            (cat_id, labels[cat_id], counts[cat_id])
            for cat_id in sorted(
                counts.keys(),
                key=lambda cid: (-counts[cid], _LANG_CATEGORY_RANK.get(cid, 999)),
            )
        ]

    def list_records(
        self,
        starred_only: bool = False,
        words_only: bool = False,
        query: str = "",
        lang: str = "",
        lang_category: str = "",
    ) -> list[HistoryRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if starred_only:
            clauses.append("starred = 1")
        if words_only:
            clauses.append("is_word = 1")
        if lang and lang != "all":
            clauses.append("detected_lang = ?")
            params.append(lang)
        q = query.strip()
        if q:
            like = f"%{q}%"
            clauses.append(
                "(source_text LIKE ? OR translated_text LIKE ? OR phonetic LIKE ? "
                "OR sources LIKE ? OR definitions_json LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM query_history {where_sql} ORDER BY timestamp DESC, id DESC"
        with closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
            records = [self._row_to_record(r) for r in rows]

        if lang_category and lang_category != "all":
            records = [r for r in records if r.lang_category == lang_category]
        return records

    def export_markdown(
        self,
        starred_only: bool = True,
        records: list[HistoryRecord] | None = None,
        group_by_lang: bool = False,
    ) -> str:
        items = records if records is not None else self.list_records(starred_only=starred_only)
        if records is not None:
            title = f"# DeskTranslate 查词导出（共 {len(items)} 条）"
        else:
            title = "# DeskTranslate 生词本" if starred_only else "# DeskTranslate 查词数据库"
        lines = [title, ""]

        def _append_item(r: HistoryRecord) -> None:
            star = "★ " if r.starred else ""
            ph = f" `{r.phonetic}`" if r.phonetic else ""
            lang = f" ({r.detected_lang} → {r.target_lang})" if r.detected_lang else ""
            cnt = f" ×{r.query_count}" if r.query_count > 1 else ""
            src = f" · 来源：{r.sources}" if r.sources else ""
            lines.append(f"- {star}**{r.source_text}**{ph}{lang}{cnt}：{r.translated_text}{src}")
            if r.definitions:
                for d in r.definitions[:4]:
                    pos = str(d.get("pos") or d.get("part_of_speech") or "").strip()
                    defs = "；".join(str(x) for x in (d.get("definitions") or []) if x)
                    dsrc = str(d.get("source") or "").strip()
                    if defs:
                        pos_tag = f"`{pos}` " if pos else ""
                        src_tag = f" _[{dsrc}]_" if dsrc else ""
                        lines.append(f"  - {pos_tag}{defs}{src_tag}")

        if group_by_lang and items:
            buckets: dict[str, list[HistoryRecord]] = {}
            for r in items:
                buckets.setdefault(r.lang_category, []).append(r)
            ordered_cats = sorted(
                buckets.keys(),
                key=lambda cid: (-len(buckets[cid]), _LANG_CATEGORY_RANK.get(cid, 999)),
            )
            for cid in ordered_cats:
                group_items = buckets[cid]
                cat_label = _LANG_CATEGORY_LABELS.get(cid, "其他语种")
                lines.append(f"## {cat_label}（{len(group_items)} 条）")
                lines.append("")
                for r in group_items:
                    _append_item(r)
                lines.append("")
        else:
            for r in items:
                _append_item(r)
        return "\n".join(lines).rstrip() + "\n"

    def export_csv(
        self,
        starred_only: bool = False,
        records: list[HistoryRecord] | None = None,
    ) -> str:
        """Export records as UTF-8 with BOM CSV (Excel & Anki friendly)."""
        items = records if records is not None else self.list_records(starred_only=starred_only)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "原文",
                "语言分类",
                "读音/音标",
                "译文",
                "词典释义",
                "词典来源",
                "源语言",
                "目标语言",
                "翻译引擎",
                "词汇",
                "收藏",
                "查询次数",
                "最近查询时间",
            ]
        )
        for r in items:
            writer.writerow(
                [
                    r.source_text,
                    r.lang_category_label,
                    r.phonetic,
                    r.translated_text,
                    _format_definitions_plain(r.definitions),
                    r.sources,
                    r.detected_lang,
                    r.target_lang,
                    r.provider_name,
                    "是" if r.is_word else "否",
                    "★" if r.starred else "",
                    r.query_count,
                    _format_ts(r.timestamp),
                ]
            )
        return "\ufeff" + buf.getvalue()

    def export_json(
        self,
        starred_only: bool = False,
        records: list[HistoryRecord] | None = None,
    ) -> str:
        items = records if records is not None else self.list_records(starred_only=starred_only)
        payload = {
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "count": len(items),
            "records": [asdict(r) for r in items],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    def export_sqlite(self, dest_path: Path) -> None:
        """Create a consistent standalone SQLite .db backup file."""
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as src_conn:
            with closing(sqlite3.connect(str(target))) as dst_conn:
                src_conn.backup(dst_conn)
