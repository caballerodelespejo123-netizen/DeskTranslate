"""Floating translation popup window with multilingual phonetics, audio, and LLM selector."""

from __future__ import annotations

import html
from typing import Callable

from PyQt5.QtCore import QEvent, QPoint, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QDesktopServices, QKeyEvent
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..audio import AudioPlayer
from ..config import SUPPORTED_LANGUAGES, TARGET_LANGUAGES, AppConfig
from ..history import HistoryRecord, HistoryStore
from ..translators import TranslationManager, TranslationResult
from .styles import get_theme_qss


class _TranslateWorker(QThread):
    finished_result = pyqtSignal(int, object)

    def __init__(
        self,
        seq: int,
        manager: TranslationManager,
        text: str,
        provider_id: str,
        source_lang: str,
        target_lang: str,
        enable_word_dict: bool,
        enable_wiktionary: bool,
        auto_llm_for_unconventional: bool,
        timeout: int,
    ) -> None:
        super().__init__()
        self._seq = seq
        self._manager = manager
        self._text = text
        self._provider_id = provider_id
        self._source_lang = source_lang
        self._target_lang = target_lang
        self._enable_word_dict = enable_word_dict
        self._enable_wiktionary = enable_wiktionary
        self._auto_llm = auto_llm_for_unconventional
        self._timeout = timeout

    def run(self) -> None:
        result = self._manager.translate(
            text=self._text,
            provider_id=self._provider_id,
            source_lang=self._source_lang,
            target_lang=self._target_lang,
            enable_word_dict=self._enable_word_dict,
            enable_wiktionary=self._enable_wiktionary,
            auto_llm_for_unconventional=self._auto_llm,
            timeout=self._timeout,
        )
        self.finished_result.emit(self._seq, result)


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
    """Frameless floating card displaying word/sentence/ancient translation."""

    open_settings_requested = pyqtSignal()
    open_history_requested = pyqtSignal()
    provider_changed = pyqtSignal(str)
    source_lang_changed = pyqtSignal(str)
    target_lang_changed = pyqtSignal(str)
    llm_profile_changed = pyqtSignal(str)
    _audio_status_signal = pyqtSignal(str)

    def __init__(
        self,
        config: AppConfig,
        manager: TranslationManager,
        history_store: HistoryStore | None = None,
        on_copy_suppress: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(
            None,
            Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._config = config
        self._manager = manager
        self._history = history_store
        self._on_copy_suppress = on_copy_suppress
        self._audio_player = AudioPlayer()
        self._pinned = False
        self._drag_pos: QPoint | None = None
        self._seq = 0
        self._workers: list[_TranslateWorker] = []
        self._last_result: TranslationResult | None = None
        self._current_audio_map: dict[str, str] = {}
        self._suppress_combo_signals = False

        self._audio_status_signal.connect(self._status_label_update)
        self._build_ui()
        self.apply_config(config)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        self._card = QWidget(self)
        self._card.setObjectName("PopupCard")
        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 110))
        self._card.setGraphicsEffect(shadow)
        outer.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 10)
        card_layout.setSpacing(6)

        # Header bar (draggable)
        self._header = QWidget(self._card)
        self._header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(10, 7, 8, 7)
        header_layout.setSpacing(6)

        self._mode_badge = QLabel("翻译", self._header)
        self._mode_badge.setObjectName("ModeBadge")
        header_layout.addWidget(self._mode_badge)

        self._provider_combo = QComboBox(self._header)
        for p in self._manager.list_providers():
            self._provider_combo.addItem(p.provider_name, p.provider_id)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_selected)
        header_layout.addWidget(self._provider_combo)

        self._llm_combo = QComboBox(self._header)
        self._llm_combo.setToolTip("选择大模型 (LLM)")
        self._llm_combo.currentIndexChanged.connect(self._on_llm_profile_selected)
        header_layout.addWidget(self._llm_combo)

        header_layout.addStretch(1)

        self._star_btn = QPushButton("☆", self._header)
        self._star_btn.setObjectName("IconBtn")
        self._star_btn.setToolTip("收藏到生词本")
        self._star_btn.clicked.connect(self._toggle_star)
        header_layout.addWidget(self._star_btn)

        self._history_btn = QPushButton("📖", self._header)
        self._history_btn.setObjectName("IconBtn")
        self._history_btn.setToolTip("生词本与翻译历史")
        self._history_btn.clicked.connect(self.open_history_requested.emit)
        header_layout.addWidget(self._history_btn)

        self._pin_btn = QPushButton("📌", self._header)
        self._pin_btn.setObjectName("IconBtn")
        self._pin_btn.setToolTip("固定窗口（点击外部不自动隐藏）")
        self._pin_btn.clicked.connect(self._toggle_pin)
        header_layout.addWidget(self._pin_btn)

        self._settings_btn = QPushButton("⚙", self._header)
        self._settings_btn.setObjectName("IconBtn")
        self._settings_btn.setToolTip("设置（翻译源 / 古文字 / 大模型）")
        self._settings_btn.clicked.connect(self.open_settings_requested.emit)
        header_layout.addWidget(self._settings_btn)

        self._close_btn = QPushButton("✕", self._header)
        self._close_btn.setObjectName("IconBtn")
        self._close_btn.setToolTip("关闭 (Esc)")
        self._close_btn.clicked.connect(self.hide)
        header_layout.addWidget(self._close_btn)

        card_layout.addWidget(self._header)

        # Body container
        body = QWidget(self._card)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 2, 12, 0)
        body_layout.setSpacing(7)

        # Language selector row (Source -> Target, including minority & ancient languages)
        lang_row = QHBoxLayout()
        lang_row.setContentsMargins(0, 0, 0, 0)
        lang_row.setSpacing(6)

        self._source_combo = QComboBox(body)
        self._source_combo.setToolTip("源语言（支持小语种与古文字）")
        for code, label in SUPPORTED_LANGUAGES:
            short = label.split(" (")[0]
            self._source_combo.addItem(short, code)
        self._source_combo.currentIndexChanged.connect(self._on_source_selected)
        lang_row.addWidget(self._source_combo, 1)

        self._swap_btn = QPushButton("⇄", body)
        self._swap_btn.setObjectName("IconBtn")
        self._swap_btn.setToolTip("互换源语言与目标语言")
        self._swap_btn.clicked.connect(self._swap_languages)
        lang_row.addWidget(self._swap_btn)

        self._target_combo = QComboBox(body)
        self._target_combo.setToolTip("目标语言")
        for code, label in TARGET_LANGUAGES:
            short = "智能中↔英" if code == "auto" else label.split(" (")[0]
            self._target_combo.addItem(short, code)
        self._target_combo.currentIndexChanged.connect(self._on_target_selected)
        lang_row.addWidget(self._target_combo, 1)

        body_layout.addLayout(lang_row)

        # Editable source text box
        self._source_edit = _SourceTextEdit(body)
        self._source_edit.setObjectName("SourceEdit")
        self._source_edit.setPlaceholderText(
            "选中文本右键/快捷键翻译，或在此直接输入（支持小语种/古文字）后按 Ctrl+Enter..."
        )
        self._source_edit.setFixedHeight(64)
        self._source_edit.submit_requested.connect(self._retranslate_from_input)
        body_layout.addWidget(self._source_edit)

        # Translation result browser
        self._result_view = QTextBrowser(body)
        self._result_view.setObjectName("ResultView")
        self._result_view.setOpenLinks(False)
        self._result_view.anchorClicked.connect(self._on_anchor_clicked)
        self._result_view.setMinimumHeight(165)
        body_layout.addWidget(self._result_view, 1)

        # Bottom action bar
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(0, 2, 0, 0)
        footer_layout.setSpacing(8)

        self._status_label = QLabel("就绪", body)
        self._status_label.setObjectName("StatusLabel")
        footer_layout.addWidget(self._status_label, 1)

        self._clear_btn = QPushButton("清空", body)
        self._clear_btn.setObjectName("SecondaryBtn")
        self._clear_btn.clicked.connect(self._clear_all)
        footer_layout.addWidget(self._clear_btn)

        self._translate_btn = QPushButton("翻译", body)
        self._translate_btn.setObjectName("SecondaryBtn")
        self._translate_btn.setToolTip("重新翻译 (Ctrl+Enter)")
        self._translate_btn.clicked.connect(self._retranslate_from_input)
        footer_layout.addWidget(self._translate_btn)

        self._copy_btn = QPushButton("复制译文", body)
        self._copy_btn.setObjectName("PrimaryBtn")
        self._copy_btn.clicked.connect(self._copy_translation)
        footer_layout.addWidget(self._copy_btn)

        body_layout.addLayout(footer_layout)
        card_layout.addWidget(body, 1)

    def stop_audio(self) -> None:
        self._audio_player.stop()

    def apply_config(self, config: AppConfig) -> None:
        self._config = config
        self.setStyleSheet(get_theme_qss(config.theme))
        self.setFixedWidth(max(420, config.popup_width))
        self.setMaximumHeight(max(400, config.popup_max_height))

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
        self._source_edit.setPlainText(cleaned)
        if near_cursor or not self.isVisible():
            self._position_window(near_cursor=near_cursor)
        self.show()
        self.raise_()
        self.activateWindow()
        if cleaned:
            self._start_translation(cleaned)
        else:
            self._mode_badge.setText("翻译")
            self._result_view.setHtml(
                "<p style='color:#8E95A8;'>请输入或选中需要翻译的单词、句子或古文字。</p>"
            )
            self._status_label.setText("等待输入")

    def show_empty(self) -> None:
        self._position_window(near_cursor=False)
        self.show()
        self.raise_()
        self.activateWindow()
        self._source_edit.setFocus()

    def _position_window(self, near_cursor: bool) -> None:
        self.adjustSize()
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = self.width()
        h = max(self.height(), 400)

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

        self._status_label.setText("正在翻译...")
        self._result_view.setHtml(
            "<p style='color:#60A5FA; margin-top:8px;'>⏳ 正在请求翻译源与音标词典...</p>"
        )

        worker = _TranslateWorker(
            seq=seq,
            manager=self._manager,
            text=text,
            provider_id=provider_id,
            source_lang=source_lang,
            target_lang=target_lang,
            enable_word_dict=self._config.enable_word_dict,
            enable_wiktionary=self._config.enable_wiktionary,
            auto_llm_for_unconventional=self._config.auto_llm_for_unconventional,
            timeout=self._config.request_timeout,
        )
        worker.finished_result.connect(self._on_translation_done)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._workers.append(worker)
        worker.start()

    def _cleanup_worker(self, worker: _TranslateWorker) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()

    def _on_translation_done(self, seq: int, result: TranslationResult) -> None:
        if seq != self._seq:
            return
        self._last_result = result
        if result.ok and self._history and result.source_text:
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
                )
            )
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
        self._star_btn.setProperty("starred", "true" if starred else "false")
        self._star_btn.style().unpolish(self._star_btn)
        self._star_btn.style().polish(self._star_btn)

    def _toggle_star(self) -> None:
        if not self._history or not self._last_result or not self._last_result.source_text:
            return
        self._history.toggle_star(self._last_result.source_text)
        self._update_star_icon()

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
        is_dark = self._config.theme != "light"
        muted = "#9CA3AF" if is_dark else "#6B7280"
        accent = "#60A5FA" if is_dark else "#2563EB"
        pos_bg = "#31364A" if is_dark else "#E0E7FF"
        pos_fg = "#93C5FD" if is_dark else "#1D4ED8"
        chip_bg = "#2A3248" if is_dark else "#EFF6FF"
        note_bg = "#2A2D3A" if is_dark else "#F3F4F6"
        warn_bg = "#3A2F1E" if is_dark else "#FEF3C7"
        warn_fg = "#FCD34D" if is_dark else "#92400E"
        divider = "#353846" if is_dark else "#E5E7EB"

        self._current_audio_map = {}

        if not result.ok:
            self._mode_badge.setText("失败")
            self._status_label.setText(result.provider_name or "翻译失败")
            err = html.escape(result.error or "未知错误")
            self._result_view.setHtml(
                f"<div style='color:#F87171; line-height:1.6;'>"
                f"<b>翻译失败</b><br>{err}<br>"
                f"<span style='color:{muted}; font-size:12px;'>提示：可在顶部下拉框切换其他翻译源，或点击 ⚙ 配置大模型。</span>"
                f"</div>"
            )
            return

        if result.is_ancient and result.is_word:
            self._mode_badge.setText("古文字·词典")
        elif result.is_ancient:
            self._mode_badge.setText("古文字/小语种")
        elif result.is_word:
            self._mode_badge.setText("单词词典")
        else:
            self._mode_badge.setText("句子翻译")

        lang_info = f"{result.detected_lang or 'auto'} → {result.target_lang}"
        auto_tag = " [智能路由]" if result.used_llm_fallback else ""
        self._status_label.setText(f"{result.provider_name}{auto_tag}  |  {lang_info}")

        parts: list[str] = []

        # Headline for words (or short ancient phrases) + clickable audio buttons
        if result.is_word or result.phonetic or result.phonetics_list or result.audio_urls:
            audio_chips: list[str] = []
            for idx, (lbl, src) in enumerate(result.audio_urls[:3]):
                key = f"play:{idx}"
                self._current_audio_map[key] = src
                audio_chips.append(
                    f"<a href='{key}' style='background:{chip_bg}; color:{accent}; "
                    f"text-decoration:none; padding:2px 7px; border-radius:4px; "
                    f"font-size:11.5px; margin-right:6px;'>🔊 {html.escape(lbl)}</a>"
                )

            if result.is_word:
                word_html = html.escape(result.source_text)
                inline_ipa = (
                    f"&nbsp;&nbsp;<span style='color:{accent}; font-size:13px;'>"
                    f"{html.escape(result.phonetic)}</span>"
                    if result.phonetic
                    else ""
                )
                parts.append(
                    f"<div style='margin-bottom:5px;'>"
                    f"<span style='font-size:18px; font-weight:bold;'>{word_html}</span>"
                    f"{inline_ipa}</div>"
                )
            elif result.phonetic:
                parts.append(
                    f"<div style='color:{accent}; font-size:12.5px; margin-bottom:4px;'>"
                    f"读音 / 音标：{html.escape(result.phonetic)}</div>"
                )

            if audio_chips:
                parts.append(f"<div style='margin-bottom:6px;'>{''.join(audio_chips)}</div>")

            # Detailed multi-accent / ancient phonetics list
            if result.phonetics_list:
                ph_items = []
                for lbl, val in result.phonetics_list[:5]:
                    ph_items.append(
                        f"<span style='color:{muted}; font-size:11.5px;'>{html.escape(lbl)}:</span> "
                        f"<span style='color:{accent}; font-size:12px;'>{html.escape(val)}</span>"
                    )
                parts.append(
                    f"<div style='margin-bottom:6px; line-height:1.5;'>"
                    f"{' &nbsp;|&nbsp; '.join(ph_items)}</div>"
                )

        # Primary translated text
        trans_html = html.escape(result.translated_text).replace("\n", "<br>")
        parts.append(
            f"<div style='font-size:15px; font-weight:600; line-height:1.65; margin-bottom:8px;'>"
            f"{trans_html}</div>"
        )

        # Pronunciation / reading guide (ancient readings, stress, special sounds)
        if result.reading_guide:
            parts.append(
                f"<div style='background:{note_bg}; padding:6px 8px; border-radius:6px; "
                f"margin-bottom:7px; font-size:12px; line-height:1.5;'>"
                f"<b style='color:{accent};'>发音提示：</b>{html.escape(result.reading_guide)}</div>"
            )

        # Bilingual / LLM word entries
        if result.word_entries:
            parts.append(
                f"<hr style='border:none; border-top:1px solid {divider}; margin:7px 0;'>"
            )
            for entry in result.word_entries:
                pos = html.escape(entry.part_of_speech)
                defs = html.escape("; ".join(entry.definitions))
                badge = (
                    f"<span style='background:{pos_bg}; color:{pos_fg}; "
                    f"padding:1px 6px; border-radius:4px; font-size:11px;'>{pos}</span> "
                    if pos
                    else ""
                )
                parts.append(
                    f"<div style='margin:4px 0; line-height:1.5; font-size:13px;'>"
                    f"{badge}{defs}</div>"
                )
                for ex in entry.examples[:1]:
                    parts.append(
                        f"<div style='margin:2px 0 3px 12px; color:{muted}; "
                        f"font-style:italic; font-size:12px;'>“{html.escape(ex)}”</div>"
                    )

        # Cultural / etymology / Classical Chinese glosses
        if result.cultural_notes:
            parts.append(
                f"<div style='background:{note_bg}; padding:6px 8px; border-radius:6px; "
                f"margin-top:7px; font-size:12px; line-height:1.5;'>"
                f"<b style='color:{accent};'>注释与词源：</b>{html.escape(result.cultural_notes)}</div>"
            )

        # English dictionary enrichment
        if result.english_entries:
            parts.append(
                f"<hr style='border:none; border-top:1px solid {divider}; margin:8px 0;'>"
                f"<div style='color:{muted}; font-size:11px; margin-bottom:4px;'>英英释义 & 例句</div>"
            )
            for entry in result.english_entries[:3]:
                pos = html.escape(entry.part_of_speech)
                parts.append(
                    f"<div style='margin-top:6px;'>"
                    f"<span style='background:{pos_bg}; color:{pos_fg}; "
                    f"padding:1px 6px; border-radius:4px; font-size:11px;'>{pos}</span>"
                    f"</div>"
                )
                for idx, d in enumerate(entry.definitions[:2], 1):
                    parts.append(
                        f"<div style='margin:3px 0 2px 6px; font-size:12.5px; line-height:1.45;'>"
                        f"{idx}. {html.escape(d)}</div>"
                    )
                for ex in entry.examples[:1]:
                    parts.append(
                        f"<div style='margin:2px 0 4px 12px; color:{muted}; "
                        f"font-style:italic; font-size:12px;'>“{html.escape(ex)}”</div>"
                    )
                if entry.synonyms:
                    syns = html.escape(", ".join(entry.synonyms[:5]))
                    parts.append(
                        f"<div style='margin:2px 0 4px 12px; color:{accent}; font-size:11.5px;'>"
                        f"近义词: {syns}</div>"
                    )

        # Alternatives
        if result.alternatives:
            parts.append(
                f"<hr style='border:none; border-top:1px solid {divider}; margin:8px 0;'>"
                f"<div style='color:{muted}; font-size:11px; margin-bottom:4px;'>备选译文</div>"
            )
            for alt in result.alternatives:
                parts.append(
                    f"<div style='margin:2px 0; font-size:12.5px;'>• {html.escape(alt)}</div>"
                )

        # Non-intrusive hint banner (e.g. ancient text detected without LLM key)
        if result.hint_message:
            parts.append(
                f"<div style='background:{warn_bg}; color:{warn_fg}; padding:6px 8px; "
                f"border-radius:6px; margin-top:8px; font-size:11.5px; line-height:1.45;'>"
                f"💡 {html.escape(result.hint_message)}</div>"
            )

        self._result_view.setHtml("".join(parts))

    def _copy_translation(self) -> None:
        if not self._last_result or not self._last_result.translated_text:
            return
        text = self._last_result.translated_text
        if self._on_copy_suppress:
            self._on_copy_suppress(text)
        QApplication.clipboard().setText(text)
        self._copy_btn.setText("已复制 ✓")
        QTimer.singleShot(1200, lambda: self._copy_btn.setText("复制译文"))

    def _toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self._pin_btn.setProperty("pinned", "true" if self._pinned else "false")
        self._pin_btn.style().unpolish(self._pin_btn)
        self._pin_btn.style().polish(self._pin_btn)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if (
            event.type() == QEvent.ActivationChange
            and not self.isActiveWindow()
            and self._config.auto_hide_on_blur
            and not self._pinned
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
