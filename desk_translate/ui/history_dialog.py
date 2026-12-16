"""History and Vocabulary Book dialog for reviewing and exporting translations."""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabBar,
    QVBoxLayout,
)

from ..history import HistoryStore


class HistoryDialog(QDialog):
    """Browse translation history and starred vocabulary book."""

    item_selected = pyqtSignal(str)  # emits source_text to re-translate/view

    def __init__(self, store: HistoryStore, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("DeskTranslate 生词本与翻译历史")
        self.resize(520, 460)
        self._store = store
        self._starred_only = True

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        # Tabs: Starred Vocab vs All History
        self._tabs = QTabBar(self)
        self._tabs.addTab("★ 生词本")
        self._tabs.addTab("🕒 翻译历史")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabs)

        # Search bar
        self._search = QLineEdit(self)
        self._search.setPlaceholderText("搜索原文、译文或音标...")
        self._search.textChanged.connect(self._refresh)
        layout.addWidget(self._search)

        # List view
        self._list = QListWidget(self)
        self._list.itemDoubleClicked.connect(self._on_open_selected)
        layout.addWidget(self._list, 1)

        # Action bar
        actions = QHBoxLayout()
        open_btn = QPushButton("打开并朗读", self)
        open_btn.clicked.connect(self._on_open_selected)
        actions.addWidget(open_btn)

        star_btn = QPushButton("收藏 / 取消收藏", self)
        star_btn.clicked.connect(self._on_toggle_star)
        actions.addWidget(star_btn)

        del_btn = QPushButton("删除选中", self)
        del_btn.clicked.connect(self._on_delete_selected)
        actions.addWidget(del_btn)

        actions.addStretch(1)

        export_btn = QPushButton("导出 Markdown", self)
        export_btn.clicked.connect(self._on_export)
        actions.addWidget(export_btn)

        layout.addLayout(actions)
        self._refresh()

    def _on_tab_changed(self, idx: int) -> None:
        self._starred_only = idx == 0
        self._refresh()

    def _refresh(self) -> None:
        self._list.clear()
        records = self._store.list_records(
            starred_only=self._starred_only,
            query=self._search.text(),
        )
        for rec in records:
            star = "★ " if rec.starred else "   "
            ph = f"  {rec.phonetic}" if rec.phonetic else ""
            preview = rec.translated_text.replace("\n", " ")[:70]
            label = f"{star}{rec.source_text}{ph}\n     → {preview}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, rec.source_text)
            self._list.addItem(item)

    def _selected_source(self) -> str:
        item = self._list.currentItem()
        return str(item.data(Qt.UserRole)) if item else ""

    def _on_open_selected(self) -> None:
        src = self._selected_source()
        if src:
            self.item_selected.emit(src)
            self.accept()

    def _on_toggle_star(self) -> None:
        src = self._selected_source()
        if src:
            self._store.toggle_star(src)
            self._refresh()

    def _on_delete_selected(self) -> None:
        src = self._selected_source()
        if src:
            self._store.delete(src)
            self._refresh()

    def _on_export(self) -> None:
        default_name = "desk_translate_vocab.md" if self._starred_only else "desk_translate_history.md"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出为 Markdown",
            default_name,
            "Markdown Files (*.md);;All Files (*)",
        )
        if not path:
            return
        try:
            content = self._store.export_markdown(starred_only=self._starred_only)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            QMessageBox.information(self, "导出成功", f"已导出到：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
