"""SQLite query database, vocabulary book, selective cleanup, and multi-format export UI."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QAction,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..history import HistoryRecord, HistoryStore


def _fmt_time(ts: float) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")
    except Exception:
        return ""


class HistoryPanel(QWidget):
    """Reusable SQLite query database panel with language classification, checkboxes, cleanup & export."""

    item_selected = pyqtSignal(str)  # emits source_text to re-translate/view
    data_changed = pyqtSignal()      # emitted after star/delete/clear mutations

    _COL_CHECK = 0
    _COL_SOURCE = 1
    _COL_LANG = 2
    _COL_PHONETIC = 3
    _COL_TRANS = 4
    _COL_SOURCES = 5
    _COL_COUNT = 6
    _COL_TIME = 7

    def __init__(self, store: HistoryStore, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._tab_index = 0  # 0=all, 1=words_only, 2=starred_only
        self._active_lang_category = "all"
        self._records: list[HistoryRecord] = []
        self._updating_table = False
        self._lang_chips: dict[str, QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        # Tabs: All records / Words only / Starred vocabulary
        self._tabs = QTabBar(self)
        self._tabs.addTab("◷ 全部查词记录")
        self._tabs.addTab("≡ 仅看词汇")
        self._tabs.addTab("★ 生词本")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabs)

        # Horizontal language category pill bar (classifies 生词本 & 查词库 by language)
        self._lang_scroll = QScrollArea(self)
        self._lang_scroll.setObjectName("LangChipScroll")
        self._lang_scroll.setFrameShape(QFrame.NoFrame)
        self._lang_scroll.setWidgetResizable(True)
        self._lang_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._lang_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._lang_scroll.setFixedHeight(38)

        self._lang_chip_container = QWidget(self._lang_scroll)
        self._lang_chip_container.setObjectName("LangChipContainer")
        self._lang_chip_layout = QHBoxLayout(self._lang_chip_container)
        self._lang_chip_layout.setContentsMargins(0, 2, 0, 2)
        self._lang_chip_layout.setSpacing(6)
        self._lang_scroll.setWidget(self._lang_chip_container)
        layout.addWidget(self._lang_scroll)

        # Search + language category dropdown (synced with category pills)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self._search = QLineEdit(self)
        self._search.setPlaceholderText("搜索原文、译文、读音/音标、词典释义或来源...")
        self._search.textChanged.connect(self.refresh)
        filter_row.addWidget(self._search, 1)

        self._lang_combo = QComboBox(self)
        self._lang_combo.setMinimumWidth(130)
        self._lang_combo.addItem("全部语言", "all")
        self._lang_combo.currentIndexChanged.connect(self._on_lang_combo_changed)
        filter_row.addWidget(self._lang_combo)
        layout.addLayout(filter_row)

        # Manual selection toolbar
        sel_row = QHBoxLayout()
        sel_row.setSpacing(6)

        for label, handler in (
            ("全选", self.select_all),
            ("取消全选", self.clear_selection),
            ("反选", self.invert_selection),
            ("勾选未收藏", self.select_unstarred),
        ):
            btn = QPushButton(label, self)
            btn.setObjectName("SecondaryBtn")
            btn.clicked.connect(handler)
            sel_row.addWidget(btn)

        sel_row.addStretch(1)

        self._selection_label = QLabel("已勾选 0 项", self)
        self._selection_label.setObjectName("StatusLabel")
        sel_row.addWidget(self._selection_label)
        layout.addLayout(sel_row)

        # Checkable multi-column table
        self._table = QTableWidget(0, 8, self)
        self._table.setHorizontalHeaderLabels(
            ["选", "词条 / 原文", "语言", "读音 / 音标", "译文 / 释义", "来源", "次数", "最近查询"]
        )
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)

        header = self._table.horizontalHeader()
        header.setSectionResizeMode(self._COL_CHECK, QHeaderView.Fixed)
        self._table.setColumnWidth(self._COL_CHECK, 30)
        header.setSectionResizeMode(self._COL_SOURCE, QHeaderView.Interactive)
        self._table.setColumnWidth(self._COL_SOURCE, 128)
        header.setSectionResizeMode(self._COL_LANG, QHeaderView.Fixed)
        self._table.setColumnWidth(self._COL_LANG, 64)
        header.setSectionResizeMode(self._COL_PHONETIC, QHeaderView.Interactive)
        self._table.setColumnWidth(self._COL_PHONETIC, 90)
        header.setSectionResizeMode(self._COL_TRANS, QHeaderView.Stretch)
        header.setSectionResizeMode(self._COL_SOURCES, QHeaderView.Interactive)
        self._table.setColumnWidth(self._COL_SOURCES, 84)
        header.setSectionResizeMode(self._COL_COUNT, QHeaderView.Fixed)
        self._table.setColumnWidth(self._COL_COUNT, 38)
        header.setSectionResizeMode(self._COL_TIME, QHeaderView.Fixed)
        self._table.setColumnWidth(self._COL_TIME, 98)

        self._table.itemChanged.connect(self._on_item_changed)
        self._table.itemDoubleClicked.connect(self._on_row_double_clicked)
        layout.addWidget(self._table, 1)

        # Bottom action bar: Open / Star / Selective Delete / Batch Cleanup / Export
        actions = QHBoxLayout()
        actions.setSpacing(6)

        open_btn = QPushButton("打开并朗读", self)
        open_btn.setObjectName("PrimaryBtn")
        open_btn.clicked.connect(self._on_open_selected)
        actions.addWidget(open_btn)

        star_btn = QPushButton("★ 收藏 / 取消", self)
        star_btn.setObjectName("SecondaryBtn")
        star_btn.clicked.connect(self._on_toggle_star)
        actions.addWidget(star_btn)

        self._delete_btn = QPushButton("清理已勾选", self)
        self._delete_btn.setObjectName("SecondaryBtn")
        self._delete_btn.clicked.connect(self._on_delete_checked)
        actions.addWidget(self._delete_btn)

        cleanup_btn = QPushButton("批量清理", self)
        cleanup_btn.setObjectName("SecondaryBtn")
        self._cleanup_menu = QMenu(cleanup_btn)

        act_unstarred = QAction("清理所有未收藏记录", self._cleanup_menu)
        act_unstarred.triggered.connect(self._on_clear_unstarred)
        self._cleanup_menu.addAction(act_unstarred)

        act_7d = QAction("清理 7 天前未收藏记录", self._cleanup_menu)
        act_7d.triggered.connect(lambda: self._on_clear_older_than(7))
        self._cleanup_menu.addAction(act_7d)

        act_30d = QAction("清理 30 天前未收藏记录", self._cleanup_menu)
        act_30d.triggered.connect(lambda: self._on_clear_older_than(30))
        self._cleanup_menu.addAction(act_30d)

        self._cleanup_menu.addSeparator()

        act_all = QAction("清空整个数据库...", self._cleanup_menu)
        act_all.triggered.connect(self._on_clear_all)
        self._cleanup_menu.addAction(act_all)

        cleanup_btn.setMenu(self._cleanup_menu)
        actions.addWidget(cleanup_btn)

        actions.addStretch(1)

        self._export_btn = QPushButton("导出", self)
        self._export_btn.setObjectName("SecondaryBtn")
        self._export_menu = QMenu(self._export_btn)
        self._export_menu.aboutToShow.connect(self._rebuild_export_menu)
        self._export_btn.setMenu(self._export_menu)
        actions.addWidget(self._export_btn)

        layout.addLayout(actions)

        # Database stats footer
        self._stats_label = QLabel("", self)
        self._stats_label.setObjectName("StatusLabel")
        self._stats_label.setToolTip(f"SQLite 数据库路径：{self._store.db_path}")
        layout.addWidget(self._stats_label)

        self.reload_all()

    @property
    def active_lang_category(self) -> str:
        return self._active_lang_category

    def open_tab(self, index: int, reset_lang: bool = True) -> None:
        """Switch to a tab and reload language categories & rows in a single pass."""
        if not (0 <= index < self._tabs.count()):
            return
        self._tab_index = index
        if reset_lang:
            self._active_lang_category = "all"
        self._tabs.blockSignals(True)
        try:
            self._tabs.setCurrentIndex(index)
        finally:
            self._tabs.blockSignals(False)
        self.reload_all()

    def set_tab(self, index: int) -> None:
        self.open_tab(index)

    def set_lang_category(self, category_id: str) -> None:
        cat = category_id or "all"
        self._active_lang_category = cat
        self._lang_combo.blockSignals(True)
        try:
            idx = self._lang_combo.findData(cat)
            self._lang_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._lang_combo.blockSignals(False)
        self._sync_chip_active_state()
        self.refresh()

    def set_search_query(self, query: str) -> None:
        self._search.setText(query)

    def reload_all(self) -> None:
        self._reload_languages()
        self.refresh()

    def _on_tab_changed(self, idx: int) -> None:
        self._tab_index = idx
        self._active_lang_category = "all"
        self.reload_all()

    def _on_lang_combo_changed(self) -> None:
        cat = str(self._lang_combo.currentData() or "all")
        if cat != self._active_lang_category:
            self._active_lang_category = cat
            self._sync_chip_active_state()
        self.refresh()

    def _sync_chip_active_state(self) -> None:
        for cid, btn in self._lang_chips.items():
            want = "true" if cid == self._active_lang_category else "false"
            if btn.property("active") != want:
                btn.setProperty("active", want)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                btn.update()

    def _reload_languages(self) -> None:
        starred_only = self._tab_index == 2
        words_only = self._tab_index == 1
        categories = self._store.list_language_categories(
            starred_only=starred_only,
            words_only=words_only,
        )
        total_in_tab = sum(cnt for _, _, cnt in categories)
        valid_ids = {cid for cid, _, _ in categories}
        if self._active_lang_category != "all" and self._active_lang_category not in valid_ids:
            self._active_lang_category = "all"

        # 1. Sync language category dropdown
        self._lang_combo.blockSignals(True)
        try:
            self._lang_combo.clear()
            self._lang_combo.addItem(f"全部语言 ({total_in_tab})", "all")
            for cid, label, cnt in categories:
                self._lang_combo.addItem(f"{label} ({cnt})", cid)
            idx = self._lang_combo.findData(self._active_lang_category)
            self._lang_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._lang_combo.blockSignals(False)

        # 2. Rebuild horizontal clickable language category pills cleanly (no ghost overlap)
        while self._lang_chip_layout.count():
            item = self._lang_chip_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._lang_chips.clear()

        chip_specs: list[tuple[str, str, str]] = [("all", f"全部 ({total_in_tab})", "查看全部语言")]
        for cid, label, cnt in categories:
            short_lbl = label.split(" / ")[0]
            chip_specs.append((cid, f"{short_lbl} ({cnt})", f"仅显示「{label}」({cnt} 条)"))

        for cid, text, tip in chip_specs:
            btn = QPushButton(text, self._lang_chip_container)
            btn.setObjectName("LangChip")
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("active", "true" if cid == self._active_lang_category else "false")
            btn.clicked.connect(lambda _=False, c=cid: self.set_lang_category(c))
            self._lang_chip_layout.addWidget(btn)
            self._lang_chips[cid] = btn
        self._lang_chip_layout.addStretch(1)

    def refresh(self) -> None:
        starred_only = self._tab_index == 2
        words_only = self._tab_index == 1
        lang_cat = self._active_lang_category or "all"
        self._records = self._store.list_records(
            starred_only=starred_only,
            words_only=words_only,
            query=self._search.text(),
            lang_category=lang_cat,
        )

        self._updating_table = True
        try:
            self._table.setRowCount(len(self._records))
            for row, rec in enumerate(self._records):
                chk_item = QTableWidgetItem()
                chk_item.setFlags(
                    Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable
                )
                chk_item.setCheckState(Qt.Unchecked)
                chk_item.setData(Qt.UserRole, rec.id)
                chk_item.setData(Qt.UserRole + 1, rec.source_text)
                self._table.setItem(row, self._COL_CHECK, chk_item)

                star_prefix = "★ " if rec.starred else ""
                src_item = QTableWidgetItem(f"{star_prefix}{rec.source_text}")
                src_item.setToolTip(
                    f"{rec.source_text} ({rec.detected_lang or 'auto'} → {rec.target_lang or 'auto'})"
                )
                self._table.setItem(row, self._COL_SOURCE, src_item)

                lang_short = rec.lang_category_label.split(" / ")[0]
                lang_item = QTableWidgetItem(lang_short)
                lang_item.setTextAlignment(Qt.AlignCenter)
                lang_item.setToolTip(
                    f"语言分类：{rec.lang_category_label}"
                    + (f" ({rec.detected_lang})" if rec.detected_lang else "")
                )
                self._table.setItem(row, self._COL_LANG, lang_item)

                ph_item = QTableWidgetItem(rec.phonetic)
                ph_item.setToolTip(rec.phonetic)
                self._table.setItem(row, self._COL_PHONETIC, ph_item)

                trans_preview = rec.translated_text.replace("\n", " ")
                if rec.definitions:
                    first_defs = rec.definitions[0].get("definitions") or []
                    if first_defs:
                        first_gloss = str(first_defs[0])
                        if first_gloss and first_gloss not in trans_preview:
                            trans_preview = f"{trans_preview} · {first_gloss}"
                trans_item = QTableWidgetItem(trans_preview[:90])
                tip_lines = [rec.translated_text]
                for d in rec.definitions[:5]:
                    pos = str(d.get("pos") or "").strip()
                    defs = "；".join(str(x) for x in (d.get("definitions") or []) if x)
                    dsrc = str(d.get("source") or "").strip()
                    if defs:
                        tip_lines.append(f"[{pos}] {defs}" + (f" ({dsrc})" if dsrc else ""))
                trans_item.setToolTip("\n".join(tip_lines))
                self._table.setItem(row, self._COL_TRANS, trans_item)

                src_text = rec.sources or rec.provider_name
                src_col_item = QTableWidgetItem(src_text)
                src_col_item.setToolTip(src_text)
                self._table.setItem(row, self._COL_SOURCES, src_col_item)

                cnt_item = QTableWidgetItem(str(rec.query_count))
                cnt_item.setTextAlignment(Qt.AlignCenter)
                self._table.setItem(row, self._COL_COUNT, cnt_item)

                ts_item = QTableWidgetItem(_fmt_time(rec.timestamp))
                ts_item.setTextAlignment(Qt.AlignCenter)
                self._table.setItem(row, self._COL_TIME, ts_item)
        finally:
            self._updating_table = False

        self._update_selection_status()
        self._update_stats_footer()

    def _update_stats_footer(self) -> None:
        st = self._store.get_stats()
        self._stats_label.setText(
            f"SQLite 数据库：{self._store.db_path.name}  |  "
            f"共 {st['total']} 条（词汇 {st['words']} · 收藏 {st['starred']} · 累计查询 {st['total_queries']} 次）"
        )

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        if item.column() == self._COL_CHECK:
            self._update_selection_status()

    def _update_selection_status(self) -> None:
        count = len(self.checked_record_ids())
        self._selection_label.setText(f"已勾选 {count} 项")
        self._delete_btn.setText(f"清理已勾选 ({count})" if count else "删除选中")

    def set_row_checked(self, row: int, checked: bool) -> None:
        item = self._table.item(row, self._COL_CHECK)
        if item is not None:
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)

    def select_all(self) -> None:
        self._updating_table = True
        try:
            for row in range(self._table.rowCount()):
                self.set_row_checked(row, True)
        finally:
            self._updating_table = False
        self._update_selection_status()

    def clear_selection(self) -> None:
        self._updating_table = True
        try:
            for row in range(self._table.rowCount()):
                self.set_row_checked(row, False)
        finally:
            self._updating_table = False
        self._update_selection_status()

    def invert_selection(self) -> None:
        self._updating_table = True
        try:
            for row in range(self._table.rowCount()):
                item = self._table.item(row, self._COL_CHECK)
                if item is not None:
                    is_chk = item.checkState() == Qt.Checked
                    item.setCheckState(Qt.Unchecked if is_chk else Qt.Checked)
        finally:
            self._updating_table = False
        self._update_selection_status()

    def select_unstarred(self) -> None:
        self._updating_table = True
        try:
            for row, rec in enumerate(self._records):
                self.set_row_checked(row, not rec.starred)
        finally:
            self._updating_table = False
        self._update_selection_status()

    def checked_record_ids(self) -> list[int]:
        ids: list[int] = []
        for row in range(self._table.rowCount()):
            item = self._table.item(row, self._COL_CHECK)
            if item is not None and item.checkState() == Qt.Checked:
                rec_id = item.data(Qt.UserRole)
                if rec_id:
                    ids.append(int(rec_id))
        return ids

    def checked_records(self) -> list[HistoryRecord]:
        selected: list[HistoryRecord] = []
        for row, rec in enumerate(self._records):
            item = self._table.item(row, self._COL_CHECK)
            if item is not None and item.checkState() == Qt.Checked:
                selected.append(rec)
        return selected

    def _current_record(self) -> HistoryRecord | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._records):
            return self._records[row]
        return None

    def _on_row_double_clicked(self, item: QTableWidgetItem) -> None:
        if item.column() == self._COL_CHECK:
            return
        self._on_open_selected()

    def _on_open_selected(self) -> None:
        rec = self._current_record()
        if rec is None:
            checked = self.checked_records()
            rec = checked[0] if checked else None
        if rec:
            self.item_selected.emit(rec.source_text)

    def _on_toggle_star(self) -> None:
        checked = self.checked_records()
        if checked:
            target_star = any(not r.starred for r in checked)
            self._store.set_starred_many([r.source_text for r in checked], target_star)
            self.reload_all()
            self.data_changed.emit()
            return
        rec = self._current_record()
        if rec:
            self._store.toggle_star(rec.source_text)
            self.reload_all()
            self.data_changed.emit()

    def delete_checked_records(self, confirm: bool = True) -> int:
        ids = self.checked_record_ids()
        if not ids:
            rec = self._current_record()
            if rec is None:
                return 0
            ids = [rec.id]

        if confirm:
            ans = QMessageBox.question(
                self,
                "确认清理",
                f"确定要从数据库中永久删除选中的 {len(ids)} 条查词记录吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return 0

        deleted = self._store.delete_by_ids(ids)
        if deleted:
            self._store.vacuum()
        self.reload_all()
        self.data_changed.emit()
        return deleted

    def _on_delete_checked(self) -> None:
        self.delete_checked_records(confirm=True)

    def _on_clear_unstarred(self) -> None:
        st = self._store.get_stats()
        unstarred = st["total"] - st["starred"]
        if unstarred <= 0:
            QMessageBox.information(self, "提示", "当前没有未收藏的记录可清理。")
            return
        ans = QMessageBox.question(
            self,
            "清理未收藏记录",
            f"将删除 {unstarred} 条未收藏记录（保留 {st['starred']} 条生词本收藏），是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self._store.clear_unstarred()
            self._store.vacuum()
            self.reload_all()
            self.data_changed.emit()

    def _on_clear_older_than(self, days: int) -> None:
        ans = QMessageBox.question(
            self,
            "按时间清理",
            f"将删除 {days} 天前且未收藏的查词记录，是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            removed = self._store.clear_older_than(days, keep_starred=True)
            if removed:
                self._store.vacuum()
            self.reload_all()
            self.data_changed.emit()
            QMessageBox.information(self, "清理完成", f"已清理 {removed} 条记录。")

    def _on_clear_all(self) -> None:
        st = self._store.get_stats()
        if st["total"] <= 0:
            QMessageBox.information(self, "提示", "数据库当前为空。")
            return
        ans = QMessageBox.warning(
            self,
            "清空整个数据库",
            f"确定要永久清空数据库中的全部 {st['total']} 条记录（包含 {st['starred']} 条生词本收藏）吗？\n"
            "建议先通过「导出 → 备份完整 SQLite 数据库」做好备份。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self._store.clear_all()
            self._store.vacuum()
            self.reload_all()
            self.data_changed.emit()

    def _rebuild_export_menu(self) -> None:
        self._export_menu.clear()
        checked_count = len(self.checked_record_ids())
        view_count = len(self._records)

        if checked_count > 0:
            for fmt, label in (
                ("md", f"导出已勾选 ({checked_count} 项) → Markdown (.md)"),
                ("csv", f"导出已勾选 ({checked_count} 项) → CSV 表格 (.csv)"),
                ("json", f"导出已勾选 ({checked_count} 项) → JSON (.json)"),
            ):
                act = QAction(label, self._export_menu)
                act.triggered.connect(lambda _=False, f=fmt: self._prompt_export(f, checked_only=True))
                self._export_menu.addAction(act)
            self._export_menu.addSeparator()

        for fmt, label in (
            ("md_grouped", f"按语言分类导出当前列表 ({view_count} 项) → Markdown (.md)"),
            ("md", f"导出当前列表 ({view_count} 项) → Markdown (.md)"),
            ("csv", f"导出当前列表 ({view_count} 项) → CSV 表格 (.csv)"),
            ("json", f"导出当前列表 ({view_count} 项) → JSON (.json)"),
        ):
            act = QAction(label, self._export_menu)
            act.triggered.connect(lambda _=False, f=fmt: self._prompt_export(f, checked_only=False))
            self._export_menu.addAction(act)

        self._export_menu.addSeparator()
        act_db = QAction("备份完整 SQLite 数据库 (.db)", self._export_menu)
        act_db.triggered.connect(lambda: self._prompt_export("sqlite", checked_only=False))
        self._export_menu.addAction(act_db)

    def export_records(
        self,
        fmt: str,
        dest_path: Path | str,
        checked_only: bool = False,
    ) -> int:
        target = Path(dest_path)
        if fmt == "sqlite":
            self._store.export_sqlite(target)
            return self._store.get_stats()["total"]

        items = self.checked_records() if checked_only else list(self._records)
        if fmt == "md_grouped":
            content = self._store.export_markdown(records=items, group_by_lang=True)
        elif fmt == "md":
            content = self._store.export_markdown(records=items)
        elif fmt == "csv":
            content = self._store.export_csv(records=items)
        elif fmt == "json":
            content = self._store.export_json(records=items)
        else:
            raise ValueError(f"Unsupported export format: {fmt}")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return len(items)

    def _prompt_export(self, fmt: str, checked_only: bool) -> None:
        meta = {
            "md_grouped": ("desk_translate_vocab_by_lang.md", "按语言分类导出 Markdown", "Markdown (*.md);;All Files (*)"),
            "md": ("desk_translate_words.md", "导出为 Markdown", "Markdown (*.md);;All Files (*)"),
            "csv": ("desk_translate_words.csv", "导出为 CSV 表格", "CSV Files (*.csv);;All Files (*)"),
            "json": ("desk_translate_words.json", "导出为 JSON", "JSON Files (*.json);;All Files (*)"),
            "sqlite": ("desk_translate_history.db", "备份 SQLite 数据库", "SQLite Database (*.db);;All Files (*)"),
        }
        default_name, title, file_filter = meta[fmt]
        path, _ = QFileDialog.getSaveFileName(self, title, default_name, file_filter)
        if not path:
            return
        try:
            count = self.export_records(fmt, path, checked_only=checked_only)
            QMessageBox.information(self, "导出成功", f"已导出 {count} 条记录到：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))


class HistoryDialog(QDialog):
    """Standalone modal wrapper around HistoryPanel for tray menu & direct invocation."""

    item_selected = pyqtSignal(str)

    def __init__(self, store: HistoryStore, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("DeskTranslate 查词数据库与生词本")
        self.resize(820, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)

        self._panel = HistoryPanel(store, self)
        self._panel.item_selected.connect(self._on_panel_open)
        layout.addWidget(self._panel)

        # Compatibility aliases for direct table / selection helpers
        self._table = self._panel._table
        self._store = store

    def _on_panel_open(self, source_text: str) -> None:
        self.item_selected.emit(source_text)
        self.accept()

    def set_tab(self, index: int) -> None:
        self._panel.set_tab(index)

    def set_lang_category(self, category_id: str) -> None:
        self._panel.set_lang_category(category_id)

    def select_all(self) -> None:
        self._panel.select_all()

    def clear_selection(self) -> None:
        self._panel.clear_selection()

    def invert_selection(self) -> None:
        self._panel.invert_selection()

    def select_unstarred(self) -> None:
        self._panel.select_unstarred()

    def checked_record_ids(self) -> list[int]:
        return self._panel.checked_record_ids()

    def checked_records(self) -> list[HistoryRecord]:
        return self._panel.checked_records()

    def delete_checked_records(self, confirm: bool = True) -> int:
        return self._panel.delete_checked_records(confirm=confirm)

    def export_records(
        self,
        fmt: str,
        dest_path: Path | str,
        checked_only: bool = False,
    ) -> int:
        return self._panel.export_records(fmt, dest_path, checked_only=checked_only)
