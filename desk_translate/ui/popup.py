"""Clean macOS / Frost Minimalist dual-pane desktop translator workspace (LexiTranslate & SwiftTrans style)."""

from __future__ import annotations

import html
import threading
import time
from typing import Callable

from PyQt5.QtCore import QEvent, QPoint, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QDesktopServices, QKeyEvent, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QShortcut,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..audio import AudioPlayer
from ..config import SUPPORTED_LANGUAGES, TARGET_LANGUAGES, AppConfig
from ..history import HistoryRecord, HistoryStore
from ..platform_utils import (
    IS_WINDOWS,
    apply_windows_rounded_corners,
    bring_windows_hwnd_to_front,
)
from ..translators import TranslationManager, TranslationResult
from ..translators.base import WordEntry, is_hanzi_word
from .history_dialog import HistoryPanel
from .styles import get_theme_qss


class _SourceTextEdit(QPlainTextEdit):
    """Editable source input that triggers translation on Ctrl+Enter."""

    submit_requested = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and (
            event.modifiers() & Qt.ControlModifier
        ):
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class TranslatePopup(QWidget):
    """Frameless frost-minimalist dual-pane workspace with sidebar, dictionary card, and SQLite DB."""

    open_settings_requested = pyqtSignal()
    open_history_requested = pyqtSignal()
    provider_changed = pyqtSignal(str)
    source_lang_changed = pyqtSignal(str)
    target_lang_changed = pyqtSignal(str)
    llm_profile_changed = pyqtSignal(str)
    theme_changed = pyqtSignal(str)
    _audio_status_signal = pyqtSignal(str)
    _translation_done_signal = pyqtSignal(int, object)

    def __init__(
        self,
        config: AppConfig,
        manager: TranslationManager,
        history_store: HistoryStore | None = None,
        on_copy_suppress: Callable[[str], None] | None = None,
    ) -> None:
        # On Windows 11, avoid WS_EX_LAYERED (WA_TranslucentBackground) + QGraphicsDropShadowEffect
        # and Qt.Tool: Qt 5.15 layered-window software blur freezes backing-store repaints when
        # child cards expand or switch QStackedWidget pages. Use a native hardware-composited
        # Qt.Window + Win11 DWM rounded corners (DWMWCP_ROUND) instead.
        win_flags = (
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            if IS_WINDOWS
            else Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool
        )
        super().__init__(None, win_flags)
        if not IS_WINDOWS:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._config = config
        self._manager = manager
        self._history = history_store
        self._on_copy_suppress = on_copy_suppress
        self._audio_player = AudioPlayer()
        self._pinned = False
        self._sidebar_visible = True
        self._drag_pos: QPoint | None = None
        self._seq = 0
        self._last_result: TranslationResult | None = None
        self._current_audio_map: dict[str, str] = {}
        self._suppress_combo_signals = False
        self._suppress_auto_hide_until = 0.0
        self._win_dwm_applied = False
        self._history_panel: HistoryPanel | None = None

        self._audio_status_signal.connect(self._status_label_update, Qt.QueuedConnection)
        self._translation_done_signal.connect(self._on_translation_done, Qt.QueuedConnection)
        self._build_ui()
        self.apply_config(config)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        margin = 0 if IS_WINDOWS else 14
        outer.setContentsMargins(margin, margin, margin, margin)

        self._card = QWidget(self)
        self._card.setObjectName("PopupCard")
        if not IS_WINDOWS:
            shadow = QGraphicsDropShadowEffect(self._card)
            shadow.setBlurRadius(30)
            shadow.setOffset(0, 8)
            shadow.setColor(QColor(15, 23, 42, 42))
            self._card.setGraphicsEffect(shadow)
        outer.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # ── 1. Top macOS-inspired Header Bar ────────────────────────────────
        self._header = QWidget(self._card)
        self._header.setObjectName("HeaderBar")
        self._header.setFixedHeight(48)
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(14, 0, 14, 0)
        header_layout.setSpacing(8)

        # Traffic-light dots (Close / Pin / Toggle Sidebar)
        dots_box = QHBoxLayout()
        dots_box.setSpacing(7)
        self._close_dot = QPushButton("", self._header)
        self._close_dot.setObjectName("DotClose")
        self._close_dot.setFixedSize(12, 12)
        self._close_dot.setToolTip("关闭窗口 (Esc)")
        self._close_dot.clicked.connect(self.hide)
        dots_box.addWidget(self._close_dot)

        self._pin_btn = QPushButton("", self._header)
        self._pin_btn.setObjectName("DotPin")
        self._pin_btn.setFixedSize(12, 12)
        self._pin_btn.setToolTip("固定窗口（点击外部不自动隐藏）")
        self._pin_btn.clicked.connect(self._toggle_pin)
        dots_box.addWidget(self._pin_btn)

        self._expand_dot = QPushButton("", self._header)
        self._expand_dot.setObjectName("DotExpand")
        self._expand_dot.setFixedSize(12, 12)
        self._expand_dot.setToolTip("展开 / 收起左侧导航栏")
        self._expand_dot.clicked.connect(self._toggle_sidebar)
        dots_box.addWidget(self._expand_dot)
        header_layout.addLayout(dots_box)

        header_layout.addSpacing(6)

        brand_icon = QLabel("译", self._header)
        brand_icon.setObjectName("BrandIcon")
        brand_icon.setFixedSize(24, 24)
        brand_icon.setAlignment(Qt.AlignCenter)
        header_layout.addWidget(brand_icon)

        brand_title = QLabel("DeskTranslate", self._header)
        brand_title.setObjectName("BrandTitle")
        header_layout.addWidget(brand_title)

        self._mode_badge = QLabel("翻译", self._header)
        self._mode_badge.setObjectName("ModeBadge")
        self._mode_badge.setFixedHeight(22)
        header_layout.addWidget(self._mode_badge)

        header_layout.addStretch(1)

        # Quick search bar (exact LexiTranslate top-right search)
        self._quick_search = QLineEdit(self._header)
        self._quick_search.setObjectName("QuickSearch")
        self._quick_search.setPlaceholderText("搜索词库、历史... (Ctrl+K)")
        self._quick_search.setFixedSize(190, 30)
        self._quick_search.returnPressed.connect(self._on_quick_search)
        header_layout.addWidget(self._quick_search)

        # Translation engine & optional LLM profile picker
        self._provider_combo = QComboBox(self._header)
        self._provider_combo.setToolTip("选择翻译引擎")
        self._provider_combo.setFixedHeight(30)
        for p in self._manager.list_providers():
            self._provider_combo.addItem(p.provider_name, p.provider_id)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_selected)
        header_layout.addWidget(self._provider_combo)

        self._llm_combo = QComboBox(self._header)
        self._llm_combo.setToolTip("选择大模型 (LLM)")
        self._llm_combo.setFixedHeight(30)
        self._llm_combo.currentIndexChanged.connect(self._on_llm_profile_selected)
        header_layout.addWidget(self._llm_combo)

        # Light / Dark segmented pill (exact SwiftTrans top-right switch)
        theme_box = QWidget(self._header)
        theme_box.setObjectName("ThemeSwitchBox")
        theme_box.setFixedHeight(30)
        theme_layout = QHBoxLayout(theme_box)
        theme_layout.setContentsMargins(3, 3, 3, 3)
        theme_layout.setSpacing(2)

        self._light_btn = QPushButton("☀", theme_box)
        self._light_btn.setObjectName("ThemeBtn")
        self._light_btn.setFixedSize(26, 22)
        self._light_btn.setToolTip("浅色霜白主题")
        self._light_btn.clicked.connect(lambda: self._switch_theme("light"))
        theme_layout.addWidget(self._light_btn)

        self._dark_btn = QPushButton("☾", theme_box)
        self._dark_btn.setObjectName("ThemeBtn")
        self._dark_btn.setFixedSize(26, 22)
        self._dark_btn.setToolTip("深色主题")
        self._dark_btn.clicked.connect(lambda: self._switch_theme("dark"))
        theme_layout.addWidget(self._dark_btn)
        header_layout.addWidget(theme_box)

        card_layout.addWidget(self._header)

        # ── 2. Middle Split Area (Sidebar + Main Stacked Workspace) ─────────
        mid_row = QHBoxLayout()
        mid_row.setContentsMargins(0, 0, 0, 0)
        mid_row.setSpacing(0)

        # Left navigation sidebar (LexiTranslate style)
        self._sidebar = QWidget(self._card)
        self._sidebar.setObjectName("Sidebar")
        self._sidebar.setFixedWidth(160)
        sb_layout = QVBoxLayout(self._sidebar)
        sb_layout.setContentsMargins(10, 14, 10, 12)
        sb_layout.setSpacing(4)

        self._nav_translate = QPushButton("文A  翻译", self._sidebar)
        self._nav_translate.setObjectName("NavBtn")
        self._nav_translate.clicked.connect(lambda: self._switch_nav("translate"))
        sb_layout.addWidget(self._nav_translate)

        self._nav_vocab = QPushButton("★   生词本", self._sidebar)
        self._nav_vocab.setObjectName("NavBtn")
        self._nav_vocab.clicked.connect(lambda: self._switch_nav("vocab"))
        sb_layout.addWidget(self._nav_vocab)

        self._nav_history = QPushButton("◷   查词库", self._sidebar)
        self._nav_history.setObjectName("NavBtn")
        self._nav_history.clicked.connect(lambda: self._switch_nav("history"))
        sb_layout.addWidget(self._nav_history)

        self._nav_settings = QPushButton("⚙   设置", self._sidebar)
        self._nav_settings.setObjectName("NavBtn")
        self._nav_settings.clicked.connect(self.open_settings_requested.emit)
        sb_layout.addWidget(self._nav_settings)

        sb_layout.addStretch(1)

        self._sidebar_stat = QLabel("SQLite 词库就绪", self._sidebar)
        self._sidebar_stat.setObjectName("SidebarStat")
        self._sidebar_stat.setWordWrap(True)
        sb_layout.addWidget(self._sidebar_stat)

        mid_row.addWidget(self._sidebar)

        # Right column: Stacked content + sleek footer bar
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self._stack = QStackedWidget(self._card)

        # ── Page 0: Dual-Pane Translator + Bottom Dictionary & Definitions ──
        trans_page = QWidget(self._stack)
        trans_layout = QVBoxLayout(trans_page)
        trans_layout.setContentsMargins(14, 14, 14, 12)
        trans_layout.setSpacing(10)

        # Language selector row (Source <-> Target)
        lang_row = QHBoxLayout()
        lang_row.setSpacing(10)

        self._source_combo = QComboBox(trans_page)
        self._source_combo.setToolTip("源语言（支持 67 种现代/小语种/古文字）")
        for code, label in SUPPORTED_LANGUAGES:
            short = label.split(" (")[0]
            self._source_combo.addItem(short, code)
        self._source_combo.currentIndexChanged.connect(self._on_source_selected)
        lang_row.addWidget(self._source_combo, 1)

        self._swap_btn = QPushButton("⇄", trans_page)
        self._swap_btn.setObjectName("SwapBtn")
        self._swap_btn.setFixedSize(36, 32)
        self._swap_btn.setToolTip("互换源语言与目标语言")
        self._swap_btn.clicked.connect(self._swap_languages)
        lang_row.addWidget(self._swap_btn)

        self._target_combo = QComboBox(trans_page)
        self._target_combo.setToolTip("目标语言")
        for code, label in TARGET_LANGUAGES:
            short = "智能中↔英" if code == "auto" else label.split(" (")[0]
            self._target_combo.addItem(short, code)
        self._target_combo.currentIndexChanged.connect(self._on_target_selected)
        lang_row.addWidget(self._target_combo, 1)
        trans_layout.addLayout(lang_row)

        # Dual side-by-side white cards
        panes_row = QHBoxLayout()
        panes_row.setSpacing(12)

        # Left white card: Source input + bottom toolbar + char counter
        source_card = QWidget(trans_page)
        source_card.setObjectName("PaneCard")
        src_card_layout = QVBoxLayout(source_card)
        src_card_layout.setContentsMargins(12, 10, 12, 8)
        src_card_layout.setSpacing(6)

        self._source_edit = _SourceTextEdit(source_card)
        self._source_edit.setObjectName("SourceEdit")
        self._source_edit.setPlaceholderText(
            "在此输入、粘贴或选中文本，支持汉字查音释义、多语种与古文字翻译..."
        )
        self._source_edit.setMinimumHeight(138)
        self._source_edit.submit_requested.connect(self._retranslate_from_input)
        self._source_edit.textChanged.connect(self._update_char_count)
        src_card_layout.addWidget(self._source_edit, 1)

        src_bar = QHBoxLayout()
        src_bar.setSpacing(4)

        self._clear_btn = QPushButton("清空", source_card)
        self._clear_btn.setObjectName("SecondaryBtn")
        self._clear_btn.clicked.connect(self._clear_all)
        src_bar.addWidget(self._clear_btn)

        self._translate_btn = QPushButton("翻译", source_card)
        self._translate_btn.setObjectName("PrimaryBtn")
        self._translate_btn.setToolTip("立即翻译 (Ctrl+Enter)")
        self._translate_btn.clicked.connect(self._retranslate_from_input)
        src_bar.addWidget(self._translate_btn)

        src_bar.addStretch(1)

        self._char_count = QLabel("0 / 5000", source_card)
        self._char_count.setObjectName("CharCount")
        src_bar.addWidget(self._char_count)
        src_card_layout.addLayout(src_bar)
        panes_row.addWidget(source_card, 1)

        # Right white card: Primary translation & phonetics + action bar
        target_card = QWidget(trans_page)
        target_card.setObjectName("PaneCard")
        tgt_card_layout = QVBoxLayout(target_card)
        tgt_card_layout.setContentsMargins(12, 10, 12, 8)
        tgt_card_layout.setSpacing(6)

        self._result_view = QTextBrowser(target_card)
        self._result_view.setObjectName("ResultView")
        self._result_view.setOpenLinks(False)
        self._result_view.anchorClicked.connect(self._on_anchor_clicked)
        self._result_view.setMinimumHeight(138)
        tgt_card_layout.addWidget(self._result_view, 1)

        tgt_bar = QHBoxLayout()
        tgt_bar.setSpacing(4)

        self._copy_btn = QPushButton("复制译文", target_card)
        self._copy_btn.setObjectName("SecondaryBtn")
        self._copy_btn.clicked.connect(self._copy_translation)
        tgt_bar.addWidget(self._copy_btn)

        self._star_btn = QPushButton("☆", target_card)
        self._star_btn.setObjectName("IconBtn")
        self._star_btn.setToolTip("收藏到生词本")
        self._star_btn.clicked.connect(self._toggle_star)
        tgt_bar.addWidget(self._star_btn)

        self._history_btn = QPushButton("词库", target_card)
        self._history_btn.setObjectName("SecondaryBtn")
        self._history_btn.setToolTip("查词数据库 / 导出与清理")
        self._history_btn.clicked.connect(self._open_history_view)
        tgt_bar.addWidget(self._history_btn)

        tgt_bar.addStretch(1)
        tgt_card_layout.addLayout(tgt_bar)
        panes_row.addWidget(target_card, 1)

        trans_layout.addLayout(panes_row, 2)

        # Bottom White Card: Dictionary & Definitions (LexiTranslate bottom card)
        self._dict_card = QWidget(trans_page)
        self._dict_card.setObjectName("DictCard")
        dict_layout = QVBoxLayout(self._dict_card)
        dict_layout.setContentsMargins(14, 10, 14, 10)
        dict_layout.setSpacing(4)

        self._dict_header = QLabel("词典释义与来源 · Dictionary & Definitions", self._dict_card)
        self._dict_header.setObjectName("DictHeader")
        dict_layout.addWidget(self._dict_header)

        self._dict_view = QTextBrowser(self._dict_card)
        self._dict_view.setObjectName("DictView")
        self._dict_view.setOpenLinks(False)
        self._dict_view.anchorClicked.connect(self._on_anchor_clicked)
        self._dict_view.setMinimumHeight(148)
        self._dict_view.setMaximumHeight(240)
        dict_layout.addWidget(self._dict_view, 1)

        self._dict_card.setVisible(False)
        trans_layout.addWidget(self._dict_card, 1)

        self._stack.addWidget(trans_page)

        # ── Page 1: Embedded SQLite Query Database & Vocab Panel ────────────
        db_page = QWidget(self._stack)
        db_layout = QVBoxLayout(db_page)
        db_layout.setContentsMargins(14, 12, 14, 10)
        if self._history is not None:
            self._history_panel = HistoryPanel(self._history, db_page)
            self._history_panel.item_selected.connect(self._on_db_item_open)
            self._history_panel.data_changed.connect(self._refresh_sidebar_stats)
            db_layout.addWidget(self._history_panel)
        else:
            db_layout.addWidget(QLabel("未启用查词数据库。", db_page))
        self._stack.addWidget(db_page)

        right_col.addWidget(self._stack, 1)

        # Sleek Footer Bar (SwiftTrans bottom status & shortcut bar)
        footer = QWidget(self._card)
        footer.setObjectName("FooterBar")
        footer.setFixedHeight(34)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(14, 0, 14, 0)
        footer_layout.setSpacing(10)

        self._status_label = QLabel("就绪", footer)
        self._status_label.setObjectName("StatusLabel")
        footer_layout.addWidget(self._status_label, 1)

        shortcut_hint = QLabel("Ctrl+Enter 翻译 · Ctrl+K 搜词库 · Esc 隐藏", footer)
        shortcut_hint.setObjectName("ShortcutHint")
        footer_layout.addWidget(shortcut_hint)

        right_col.addWidget(footer)
        mid_row.addLayout(right_col, 1)
        card_layout.addLayout(mid_row, 1)

        # Ctrl+K quick search shortcut
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._search_shortcut.activated.connect(self._quick_search.setFocus)

        self._switch_nav("translate")
        self._refresh_sidebar_stats()

    def _set_nav_active(self, active_btn: QPushButton) -> None:
        for btn in (self._nav_translate, self._nav_vocab, self._nav_history):
            want = "true" if btn is active_btn else "false"
            if btn.property("active") != want:
                btn.setProperty("active", want)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
                btn.update()

    def _switch_nav(self, key: str) -> None:
        if key == "translate":
            self._stack.setCurrentIndex(0)
            self._set_nav_active(self._nav_translate)
            self._sync_window_size()
        elif key == "vocab":
            if self._history_panel is not None:
                self._history_panel.open_tab(2)
                self._stack.setCurrentIndex(1)
                self._set_nav_active(self._nav_vocab)
                self._sync_window_size()
            else:
                self.open_history_requested.emit()
        elif key == "history":
            if self._history_panel is not None:
                self._history_panel.open_tab(0)
                self._stack.setCurrentIndex(1)
                self._set_nav_active(self._nav_history)
                self._sync_window_size()
            else:
                self.open_history_requested.emit()

    def _open_history_view(self) -> None:
        if self._history_panel is not None:
            self._switch_nav("history")
        else:
            self.open_history_requested.emit()

    def _on_quick_search(self) -> None:
        q = self._quick_search.text().strip()
        if self._history_panel is not None:
            self._switch_nav("history")
            self._history_panel.set_search_query(q)
        else:
            self.open_history_requested.emit()

    def _on_db_item_open(self, source_text: str) -> None:
        self._switch_nav("translate")
        self.show_and_translate(source_text, near_cursor=False)

    def _refresh_sidebar_stats(self) -> None:
        if self._history is None:
            return
        st = self._history.get_stats()
        self._sidebar_stat.setText(
            f"SQLite 词库\n共 {st['total']} 条 · 收藏 {st['starred']}"
        )

    def _target_window_width(self) -> int:
        base_w = max(880, self._config.popup_width)
        return base_w if self._sidebar_visible else max(680, base_w - 154)

    def _target_window_height(self) -> int:
        max_h = max(540, self._config.popup_max_height)
        pad = 0 if IS_WINDOWS else 28
        if self._stack.currentIndex() == 1:
            return min(max_h, 580 + pad)
        if not self._dict_card.isHidden():
            return min(max_h, 585 + pad)
        return min(max_h, 405 + pad)

    def _sync_window_size(self) -> None:
        w = self._target_window_width()
        h = self._target_window_height()
        self.setFixedWidth(w)
        if self.height() != h or self.width() != w:
            self.resize(w, h)
        # Keep window inside current screen bounds when expanding vertically
        if self.isVisible():
            screen = QApplication.screenAt(self.pos()) or QApplication.primaryScreen()
            if screen is not None:
                geo = screen.availableGeometry()
                nx = min(max(geo.left() + 6, self.x()), max(geo.left() + 6, geo.right() - w - 6))
                ny = min(max(geo.top() + 6, self.y()), max(geo.top() + 6, geo.bottom() - h - 6))
                if nx != self.x() or ny != self.y():
                    self.move(nx, ny)

    def _toggle_sidebar(self) -> None:
        self._sidebar_visible = not self._sidebar_visible
        self._sidebar.setVisible(self._sidebar_visible)
        self._sync_window_size()

    def _switch_theme(self, theme: str) -> None:
        if self._config.theme == theme:
            return
        self._config.theme = theme
        self.apply_config(self._config)
        self.theme_changed.emit(theme)

    def _update_theme_buttons(self) -> None:
        is_dark = self._config.theme == "dark"
        self._light_btn.setProperty("active", "false" if is_dark else "true")
        self._dark_btn.setProperty("active", "true" if is_dark else "false")
        for btn in (self._light_btn, self._dark_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _update_char_count(self) -> None:
        n = len(self._source_edit.toPlainText())
        self._char_count.setText(f"{n} / 5000")

    def stop_audio(self) -> None:
        self._audio_player.stop()

    def apply_config(self, config: AppConfig) -> None:
        self._config = config
        self.setStyleSheet(get_theme_qss(config.theme, native_window=IS_WINDOWS))
        self.setMaximumHeight(max(540, config.popup_max_height))
        self._sync_window_size()
        self._update_theme_buttons()

        self._suppress_combo_signals = True
        try:
            idx = self._provider_combo.findData(config.provider)
            if idx >= 0:
                self._provider_combo.setCurrentIndex(idx)

            self._llm_combo.clear()
            for prof in config.llm_profiles:
                short_name = prof.name.split(" (")[0]
                self._llm_combo.addItem(short_name, prof.id)
            l_idx = self._llm_combo.findData(config.active_llm_profile_id)
            if l_idx >= 0:
                self._llm_combo.setCurrentIndex(l_idx)
            self._llm_combo.setVisible(config.provider == "llm")

            s_idx = self._source_combo.findData(config.source_lang)
            if s_idx >= 0:
                self._source_combo.setCurrentIndex(s_idx)

            t_idx = self._target_combo.findData(config.target_lang)
            if t_idx >= 0:
                self._target_combo.setCurrentIndex(t_idx)
        finally:
            self._suppress_combo_signals = False

        if self._last_result:
            self._render_result(self._last_result)

    def show_and_translate(self, text: str, near_cursor: bool = True) -> None:
        cleaned = text.strip()
        self._suppress_auto_hide_until = time.monotonic() + 0.45
        self._switch_nav("translate")
        self._source_edit.setPlainText(cleaned)
        if near_cursor or not self.isVisible():
            self._position_window(near_cursor=near_cursor)
        self.show()
        self.raise_()
        self.activateWindow()
        if IS_WINDOWS:
            bring_windows_hwnd_to_front(int(self.winId()))
        if cleaned:
            self._start_translation(cleaned)
        else:
            self._mode_badge.setText("翻译")
            self._dict_card.setVisible(False)
            self._sync_window_size()
            self._result_view.setHtml(
                "<p style='color:#94A3B8;'>请输入或选中需要翻译的汉字、单词、句子或古文字。</p>"
            )
            self._status_label.setText("等待输入")

    def show_empty(self) -> None:
        self._suppress_auto_hide_until = time.monotonic() + 0.45
        self._switch_nav("translate")
        self._position_window(near_cursor=False)
        self.show()
        self.raise_()
        self.activateWindow()
        if IS_WINDOWS:
            bring_windows_hwnd_to_front(int(self.winId()))
        self._source_edit.setFocus()

    def _position_window(self, near_cursor: bool) -> None:
        self._sync_window_size()
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = self.width()
        h = max(self.height(), 460)

        if not near_cursor or (cursor.x() == 0 and cursor.y() == 0):
            x = geo.x() + (geo.width() - w) // 2
            y = geo.y() + (geo.height() - h) // 3
        else:
            x = cursor.x() + 14
            y = cursor.y() + 18
            if x + w > geo.right():
                x = max(geo.left() + 8, cursor.x() - w - 14)
            if y + h > geo.bottom():
                y = max(geo.top() + 8, geo.bottom() - h - 12)
        self.move(x, y)

    def _retranslate_from_input(self) -> None:
        text = self._source_edit.toPlainText().strip()
        if text:
            self._start_translation(text)

    def _on_provider_selected(self) -> None:
        if self._suppress_combo_signals:
            return
        provider_id = self._provider_combo.currentData()
        if provider_id:
            self._config.provider = provider_id
            self._llm_combo.setVisible(provider_id == "llm")
            self.provider_changed.emit(provider_id)
            self._retranslate_from_input()

    def _on_llm_profile_selected(self) -> None:
        if self._suppress_combo_signals:
            return
        profile_id = self._llm_combo.currentData()
        if profile_id:
            self._config.active_llm_profile_id = profile_id
            self.llm_profile_changed.emit(profile_id)
            self._retranslate_from_input()

    def _on_source_selected(self) -> None:
        if self._suppress_combo_signals:
            return
        source_lang = self._source_combo.currentData()
        if source_lang:
            self._config.source_lang = source_lang
            self.source_lang_changed.emit(source_lang)
            self._retranslate_from_input()

    def _on_target_selected(self) -> None:
        if self._suppress_combo_signals:
            return
        target_lang = self._target_combo.currentData()
        if target_lang:
            self._config.target_lang = target_lang
            self.target_lang_changed.emit(target_lang)
            self._retranslate_from_input()

    def _start_translation(self, text: str) -> None:
        self._seq += 1
        seq = self._seq
        provider_id = self._provider_combo.currentData() or self._config.provider
        source_lang = self._source_combo.currentData() or self._config.source_lang
        target_lang = self._target_combo.currentData() or self._config.target_lang
        enable_word_dict = self._config.enable_word_dict
        enable_wiktionary = self._config.enable_wiktionary
        auto_llm = self._config.auto_llm_for_unconventional
        timeout = self._config.request_timeout

        self._status_label.setText("正在翻译...")
        self._result_view.setHtml(
            "<p style='color:#3B82F6; margin-top:6px;'>⏳ 正在查询翻译引擎与多源词典...</p>"
        )

        def _worker() -> None:
            result = self._manager.translate(
                text=text,
                provider_id=provider_id,
                source_lang=source_lang,
                target_lang=target_lang,
                enable_word_dict=enable_word_dict,
                enable_wiktionary=enable_wiktionary,
                auto_llm_for_unconventional=auto_llm,
                timeout=timeout,
            )
            try:
                self._translation_done_signal.emit(seq, result)
            except RuntimeError:
                pass

        threading.Thread(
            target=_worker,
            daemon=True,
            name=f"DeskTranslateReq-{seq}",
        ).start()

    def _on_translation_done(self, seq: int, result: TranslationResult) -> None:
        if seq != self._seq:
            return
        self._last_result = result
        if result.ok and self._history and result.source_text:
            saved_defs: list[dict[str, object]] = []
            saved_sources: list[str] = []
            for entry in (*result.word_entries, *result.english_entries):
                src_label = (entry.source or result.provider_name or "").strip()
                if src_label and src_label not in saved_sources:
                    saved_sources.append(src_label)
                if entry.definitions:
                    saved_defs.append(
                        {
                            "pos": entry.part_of_speech,
                            "definitions": list(entry.definitions[:4]),
                            "source": src_label,
                            "source_url": entry.source_url,
                        }
                    )
            if not saved_sources and result.provider_name:
                saved_sources.append(result.provider_name)
            try:
                self._history.add(
                    HistoryRecord(
                        source_text=result.source_text,
                        translated_text=result.translated_text,
                        phonetic=result.phonetic,
                        detected_lang=result.detected_lang,
                        target_lang=result.target_lang,
                        provider_name=result.provider_name,
                        is_word=result.is_word,
                        is_ancient=result.is_ancient,
                        sources=" / ".join(saved_sources),
                        definitions=saved_defs[:10],
                    )
                )
                self._refresh_sidebar_stats()
            except Exception:
                pass
        self._update_star_icon()
        self._render_result(result)

    def _update_star_icon(self) -> None:
        starred = bool(
            self._history
            and self._last_result
            and self._last_result.source_text
            and self._history.is_starred(self._last_result.source_text)
        )
        self._star_btn.setText("★" if starred else "☆")
        want = "true" if starred else "false"
        if self._star_btn.property("starred") != want:
            self._star_btn.setProperty("starred", want)
            self._star_btn.style().unpolish(self._star_btn)
            self._star_btn.style().polish(self._star_btn)
            self._star_btn.update()

    def _toggle_star(self) -> None:
        if not self._history or not self._last_result or not self._last_result.source_text:
            return
        self._history.toggle_star(self._last_result.source_text)
        self._update_star_icon()
        self._refresh_sidebar_stats()

    def _swap_languages(self) -> None:
        src = self._source_combo.currentData()
        tgt = self._target_combo.currentData()
        if not src or not tgt or src == "auto" or tgt == "auto":
            return
        s_idx = self._source_combo.findData(tgt)
        t_idx = self._target_combo.findData(src)
        if s_idx >= 0 and t_idx >= 0:
            self._suppress_combo_signals = True
            try:
                self._source_combo.setCurrentIndex(s_idx)
                self._target_combo.setCurrentIndex(t_idx)
                self._config.source_lang = tgt
                self._config.target_lang = src
            finally:
                self._suppress_combo_signals = False
            self.source_lang_changed.emit(tgt)
            self.target_lang_changed.emit(src)
            self._retranslate_from_input()

    def _clear_all(self) -> None:
        self._source_edit.clear()
        self._result_view.clear()
        self._dict_view.clear()
        self._dict_card.setVisible(False)
        self._sync_window_size()
        self._last_result = None
        self._update_star_icon()
        self._status_label.setText("就绪")
        self._source_edit.setFocus()

    def _status_label_update(self, text: str) -> None:
        self._status_label.setText(text)

    def _on_anchor_clicked(self, url: QUrl) -> None:
        href = url.toString()
        if href.startswith("play:"):
            audio_src = self._current_audio_map.get(href)
            if audio_src:
                self._audio_player.play_async(
                    audio_src,
                    on_status=lambda msg: self._audio_status_signal.emit(msg),
                )
            return
        QDesktopServices.openUrl(url)

    def _render_result(self, result: TranslationResult) -> None:
        is_dark = self._config.theme == "dark"
        muted = "#94A3B8" if is_dark else "#64748B"
        accent = "#60A5FA" if is_dark else "#2563EB"
        pos_bg = "#27314A" if is_dark else "#EFF6FF"
        pos_fg = "#93C5FD" if is_dark else "#1D4ED8"
        chip_bg = "#222A3E" if is_dark else "#F1F5F9"
        note_bg = "#212636" if is_dark else "#F8FAFC"
        warn_bg = "#3A2F1E" if is_dark else "#FEF3C7"
        warn_fg = "#FCD34D" if is_dark else "#92400E"
        divider = "#2B3245" if is_dark else "#E5E9F2"

        self._current_audio_map = {}

        if not result.ok:
            self._mode_badge.setText("失败")
            self._status_label.setText(result.provider_name or "翻译失败")
            self._dict_card.setVisible(False)
            self._sync_window_size()
            err = html.escape(result.error or "未知错误")
            self._result_view.setHtml(
                f"<div style='color:#EF4444; line-height:1.6;'>"
                f"<b>翻译失败</b><br>{err}<br>"
                f"<span style='color:{muted}; font-size:12px;'>提示：可在顶部切换其他翻译引擎，或点击左侧「设置」配置大模型。</span>"
                f"</div>"
            )
            return

        is_hanzi = is_hanzi_word(result.source_text) and result.detected_lang not in (
            "ja", "ko", "日语", "韩语", "朝鲜语"
        )
        if result.is_ancient and result.is_word:
            self._mode_badge.setText("古文字·词典")
        elif result.is_ancient:
            self._mode_badge.setText("古文字/小语种")
        elif result.is_word and is_hanzi:
            self._mode_badge.setText("汉字词典")
        elif result.is_word:
            self._mode_badge.setText("单词词典")
        else:
            self._mode_badge.setText("句子翻译")

        lang_info = f"{result.detected_lang or 'auto'} → {result.target_lang}"
        auto_tag = " [智能路由]" if result.used_llm_fallback else ""
        self._status_label.setText(f"{result.provider_name}{auto_tag}  ·  {lang_info}")

        # ── Right Pane: Primary Translation + Phonetics + Audio Chips ───────
        main_parts: list[str] = []

        if result.is_word or result.phonetic or result.phonetics_list or result.audio_urls:
            audio_chips: list[str] = []
            for idx, (lbl, src) in enumerate(result.audio_urls[:3]):
                key = f"play:{idx}"
                self._current_audio_map[key] = src
                audio_chips.append(
                    f"<a href='{key}' style='background:{chip_bg}; color:{accent}; "
                    f"text-decoration:none; padding:2px 8px; border-radius:6px; "
                    f"font-size:11.5px; margin-right:6px;'>🔊 {html.escape(lbl)}</a>"
                )

            if result.is_word:
                word_html = html.escape(result.source_text)
                inline_ipa = (
                    f"&nbsp;&nbsp;<span style='color:{accent}; font-size:13.5px; font-weight:500;'>"
                    f"{html.escape(result.phonetic)}</span>"
                    if result.phonetic
                    else ""
                )
                main_parts.append(
                    f"<div style='margin-bottom:6px;'>"
                    f"<span style='font-size:18px; font-weight:700;'>{word_html}</span>"
                    f"{inline_ipa}</div>"
                )
            elif result.phonetic:
                main_parts.append(
                    f"<div style='color:{accent}; font-size:12.5px; margin-bottom:5px;'>"
                    f"读音 / 音标：{html.escape(result.phonetic)}</div>"
                )

            if audio_chips:
                main_parts.append(f"<div style='margin-bottom:7px;'>{''.join(audio_chips)}</div>")

            if result.phonetics_list:
                ph_items = []
                for lbl, val in result.phonetics_list[:5]:
                    ph_items.append(
                        f"<span style='color:{muted}; font-size:11.5px;'>{html.escape(lbl)}:</span> "
                        f"<span style='color:{accent}; font-size:12px;'>{html.escape(val)}</span>"
                    )
                main_parts.append(
                    f"<div style='margin-bottom:8px; line-height:1.55;'>"
                    f"{' &nbsp;|&nbsp; '.join(ph_items)}</div>"
                )

        trans_html = html.escape(result.translated_text).replace("\n", "<br>")
        main_parts.append(
            f"<div style='font-size:15.5px; font-weight:600; line-height:1.68; margin-bottom:6px;'>"
            f"{trans_html}</div>"
        )

        if result.alternatives:
            main_parts.append(
                f"<div style='margin-top:8px; padding-top:6px; border-top:1px solid {divider};'>"
                f"<span style='color:{muted}; font-size:11px;'>备选译文：</span>"
                f"<span style='font-size:12.5px;'>{html.escape(' · '.join(result.alternatives[:3]))}</span>"
                f"</div>"
            )

        if result.hint_message:
            main_parts.append(
                f"<div style='background:{warn_bg}; color:{warn_fg}; padding:6px 9px; "
                f"border-radius:7px; margin-top:8px; font-size:11.5px; line-height:1.45;'>"
                f"💡 {html.escape(result.hint_message)}</div>"
            )

        self._result_view.setHtml("".join(main_parts))

        # ── Bottom Card: Dictionary & Definitions with Explicit Sources ─────
        def _source_tag_html(src_name: str, src_url: str = "") -> str:
            label = html.escape(src_name or result.provider_name or "词典")
            tag_style = (
                f"background:{chip_bg}; color:{muted}; "
                f"padding:1px 7px; border-radius:5px; font-size:10.5px; text-decoration:none;"
            )
            if src_url and (src_url.startswith("https://") or src_url.startswith("http://")):
                safe_url = html.escape(src_url, quote=True)
                return f"<a href='{safe_url}' style='{tag_style} color:{accent};'>来源：{label} ↗</a>"
            return f"<span style='{tag_style}'>来源：{label}</span>"

        dict_parts: list[str] = []

        if result.reading_guide:
            guide_title = "读音辨析" if is_hanzi else "发音提示"
            guide_src = (
                f" {_source_tag_html(result.reading_guide_source)}"
                if result.reading_guide_source
                else ""
            )
            dict_parts.append(
                f"<div style='background:{note_bg}; padding:6px 9px; border-radius:7px; "
                f"margin-bottom:7px; font-size:12px; line-height:1.5;'>"
                f"<b style='color:{accent};'>{guide_title}：</b>{guide_src} "
                f"{html.escape(result.reading_guide)}</div>"
            )

        if result.word_entries:
            grouped: list[tuple[str, str, list[WordEntry]]] = []
            group_map: dict[tuple[str, str], list[WordEntry]] = {}
            for entry in result.word_entries:
                src_name = (entry.source or result.provider_name or "词典").strip()
                src_url = (entry.source_url or "").strip()
                gkey = (src_name, src_url)
                if gkey not in group_map:
                    bucket: list[WordEntry] = []
                    group_map[gkey] = bucket
                    grouped.append((src_name, src_url, bucket))
                group_map[gkey].append(entry)

            section_title = "汉字 / 词语释义" if is_hanzi else "词语释义"
            for idx_g, (src_name, src_url, entries) in enumerate(grouped):
                if idx_g > 0 or dict_parts:
                    dict_parts.append(
                        f"<hr style='border:none; border-top:1px solid {divider}; margin:6px 0;'>"
                    )
                dict_parts.append(
                    f"<div style='margin-bottom:4px; line-height:1.4;'>"
                    f"<span style='color:{muted}; font-size:11px; font-weight:600;'>{section_title}</span>"
                    f"&nbsp;&nbsp;{_source_tag_html(src_name, src_url)}"
                    f"</div>"
                )
                for entry in entries:
                    pos = html.escape(entry.part_of_speech)
                    defs = html.escape("；".join(entry.definitions))
                    badge = (
                        f"<span style='background:{pos_bg}; color:{pos_fg}; "
                        f"padding:1px 6px; border-radius:4px; font-size:11px;'>{pos}</span> "
                        if pos
                        else ""
                    )
                    dict_parts.append(
                        f"<div style='margin:3px 0; line-height:1.5; font-size:13px;'>"
                        f"{badge}{defs}</div>"
                    )
                    for ex in entry.examples[:1]:
                        dict_parts.append(
                            f"<div style='margin:1px 0 3px 12px; color:{muted}; "
                            f"font-style:italic; font-size:12px;'>“{html.escape(ex)}”</div>"
                        )

        if result.cultural_notes:
            note_src = f" {_source_tag_html(result.provider_name)}" if result.provider_name else ""
            dict_parts.append(
                f"<div style='background:{note_bg}; padding:6px 9px; border-radius:7px; "
                f"margin-top:6px; font-size:12px; line-height:1.5;'>"
                f"<b style='color:{accent};'>注释与词源：</b>{note_src} "
                f"{html.escape(result.cultural_notes)}</div>"
            )

        if result.english_entries:
            en_src = result.english_entries[0].source or "Free Dictionary API"
            en_url = result.english_entries[0].source_url or ""
            if dict_parts:
                dict_parts.append(
                    f"<hr style='border:none; border-top:1px solid {divider}; margin:6px 0;'>"
                )
            dict_parts.append(
                f"<div style='margin-bottom:4px; line-height:1.4;'>"
                f"<span style='color:{muted}; font-size:11px; font-weight:600;'>英英释义 & 例句</span>"
                f"&nbsp;&nbsp;{_source_tag_html(en_src, en_url)}"
                f"</div>"
            )
            for entry in result.english_entries[:3]:
                pos = html.escape(entry.part_of_speech)
                dict_parts.append(
                    f"<div style='margin-top:4px;'>"
                    f"<span style='background:{pos_bg}; color:{pos_fg}; "
                    f"padding:1px 6px; border-radius:4px; font-size:11px;'>{pos}</span>"
                    f"</div>"
                )
                for idx, d in enumerate(entry.definitions[:2], 1):
                    dict_parts.append(
                        f"<div style='margin:2px 0 2px 6px; font-size:12.5px; line-height:1.45;'>"
                        f"{idx}. {html.escape(d)}</div>"
                    )
                for ex in entry.examples[:1]:
                    dict_parts.append(
                        f"<div style='margin:2px 0 3px 12px; color:{muted}; "
                        f"font-style:italic; font-size:12px;'>“{html.escape(ex)}”</div>"
                    )
                if entry.synonyms:
                    syns = html.escape(", ".join(entry.synonyms[:5]))
                    dict_parts.append(
                        f"<div style='margin:2px 0 3px 12px; color:{accent}; font-size:11.5px;'>"
                        f"近义词: {syns}</div>"
                    )

        if dict_parts:
            self._dict_header.setText(
                "汉字读音与词典释义 · Dictionary & Definitions"
                if is_hanzi
                else "词典释义与来源 · Dictionary & Definitions"
            )
            self._dict_view.setHtml("".join(dict_parts))
            self._dict_card.setVisible(True)
        else:
            self._dict_view.clear()
            self._dict_card.setVisible(False)
        self._sync_window_size()

    def _copy_translation(self) -> None:
        if not self._last_result or not self._last_result.translated_text:
            return
        text = self._last_result.translated_text
        if self._on_copy_suppress:
            self._on_copy_suppress(text)
        QApplication.clipboard().setText(text)
        self._copy_btn.setText("✓ 已复制")
        QTimer.singleShot(1200, lambda: self._copy_btn.setText("复制译文"))

    def _toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self._pin_btn.setProperty("pinned", "true" if self._pinned else "false")
        self._pin_btn.style().unpolish(self._pin_btn)
        self._pin_btn.style().polish(self._pin_btn)
        self._status_label.setText("窗口已固定" if self._pinned else "已取消固定")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if IS_WINDOWS and not self._win_dwm_applied:
            self._win_dwm_applied = apply_windows_rounded_corners(int(self.winId()))

    def changeEvent(self, event: QEvent) -> None:
        if (
            event.type() == QEvent.ActivationChange
            and not self.isActiveWindow()
            and self._config.auto_hide_on_blur
            and not self._pinned
            and time.monotonic() >= self._suppress_auto_hide_until
            and QApplication.activePopupWidget() is None
            and QApplication.activeModalWidget() is None
            and QApplication.activeWindow() is None
        ):
            self.hide()
        super().changeEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._header.geometry().contains(
            self._card.mapFromParent(event.pos())
        ):
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
