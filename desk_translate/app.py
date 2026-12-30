"""Main application controller, system tray, and right-click floating '译' trigger."""

from __future__ import annotations

import shutil
import signal
import subprocess
import sys
import time

from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QClipboard, QCursor
from PyQt5.QtWidgets import QAction, QActionGroup, QApplication, QMenu, QSystemTrayIcon

from . import __app_name__, __version__
from .config import AppConfig
from .history import HistoryStore
from .mouse_trigger import GlobalMouseListener
from .platform_utils import IS_WINDOWS, set_autostart
from .server import BridgeSignals, LocalBridgeServer
from .translators import TranslationManager
from .ui import (
    HistoryDialog,
    QuickTranslatePill,
    SettingsDialog,
    TranslatePopup,
    create_app_icon,
)


def read_primary_selection_text(clipboard: QClipboard) -> str:
    """Read highlighted PRIMARY selection only (never falls back to standard clipboard)."""
    if clipboard.supportsSelection():
        primary = clipboard.text(QClipboard.Selection).strip()
        if primary:
            return primary

    for cmd in (
        ["wl-paste", "--primary", "--no-newline"],
        ["xclip", "-o", "-selection", "primary"],
    ):
        if shutil.which(cmd[0]):
            try:
                out = subprocess.check_output(cmd, timeout=0.45, stderr=subprocess.DEVNULL)
                text = out.decode("utf-8", errors="ignore").strip()
                if text:
                    return text
            except Exception:
                pass
    return ""


class DeskTranslateApp:
    """Coordinates tray icon, popup window, and right-click floating '译' quick trigger."""

    def __init__(self, argv: list[str]) -> None:
        self.qt_app = QApplication(argv)
        self.qt_app.setApplicationName(__app_name__)
        self.qt_app.setQuitOnLastWindowClosed(False)

        self.icon = create_app_icon()
        self.qt_app.setWindowIcon(self.icon)

        self.config = AppConfig.load()
        # Normalize legacy modes: only keep right-click floating '译' icon (or off)
        self.config.clipboard_mode = "off"
        if self.config.mouse_trigger_mode != "off":
            self.config.mouse_trigger_mode = "right_click_menu"

        self.manager = TranslationManager(self.config)
        self.history = HistoryStore()

        self._suppressed_copy_text: str | None = None
        self._sel_seq: int = 0
        self._last_sel_text: str = ""
        self._last_sel_time: float = 0.0
        self._last_left_release_time: float = 0.0
        self._win_pending_right_click_until: float = 0.0
        self._last_handled_sel_seq: int = -1
        self._last_handled_sel_text: str = ""
        self._mouse_listener: GlobalMouseListener | None = None

        self.popup = TranslatePopup(
            config=self.config,
            manager=self.manager,
            history_store=self.history,
            on_copy_suppress=self._suppress_next_copy,
        )
        self.quick_pill = QuickTranslatePill(theme=self.config.theme)
        self.quick_pill.translate_requested.connect(
            lambda txt: self.popup.show_and_translate(txt, near_cursor=True)
        )
        self.popup.open_settings_requested.connect(self.open_settings)
        self.popup.open_history_requested.connect(self.open_history)
        self.popup.provider_changed.connect(self._on_provider_changed)
        self.popup.source_lang_changed.connect(self._on_source_lang_changed)
        self.popup.target_lang_changed.connect(self._on_target_lang_changed)
        self.popup.llm_profile_changed.connect(self._on_llm_profile_changed)
        self.popup.theme_changed.connect(self._on_theme_changed)

        self._setup_tray()
        self._setup_selection_tracker()
        self._setup_mouse_trigger()
        self._setup_single_instance_server()
        self._setup_signal_handlers()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon, self.qt_app)
        self.tray.setToolTip(f"{__app_name__} 桌面翻译助手")

        menu = QMenu()

        open_act = QAction("打开翻译窗口", menu)
        open_act.triggered.connect(self.popup.show_empty)
        menu.addAction(open_act)

        hist_act = QAction("查词数据库与生词本", menu)
        hist_act.triggered.connect(self.open_history)
        menu.addAction(hist_act)

        menu.addSeparator()

        # Provider submenu
        provider_menu = QMenu("切换翻译源", menu)
        self._provider_group = QActionGroup(provider_menu)
        self._provider_group.setExclusive(True)
        self._provider_actions: dict[str, QAction] = {}
        for p in self.manager.list_providers():
            act = QAction(p.provider_name, provider_menu, checkable=True)
            act.setChecked(p.provider_id == self.config.provider)
            act.triggered.connect(
                lambda checked, pid=p.provider_id: self._select_provider_from_tray(pid)
            )
            self._provider_group.addAction(act)
            provider_menu.addAction(act)
            self._provider_actions[p.provider_id] = act
        menu.addMenu(provider_menu)

        self._right_click_act = QAction("右键弹出「译」图标", menu, checkable=True)
        self._right_click_act.setChecked(self.config.mouse_trigger_mode != "off")
        self._right_click_act.triggered.connect(self._toggle_right_click_trigger)
        menu.addAction(self._right_click_act)

        menu.addSeparator()

        settings_act = QAction("设置...", menu)
        settings_act.triggered.connect(self.open_settings)
        menu.addAction(settings_act)

        quit_act = QAction("退出", menu)
        quit_act.triggered.connect(self.quit)
        menu.addAction(quit_act)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_selection_tracker(self) -> None:
        """Track PRIMARY selection changes passively so right-click knows when fresh text is selected."""
        self._clipboard = self.qt_app.clipboard()
        if self._clipboard.supportsSelection():
            self._clipboard.selectionChanged.connect(self._on_primary_selection_changed)
            initial = read_primary_selection_text(self._clipboard)
            if initial:
                self._last_sel_text = initial
                self._last_handled_sel_text = initial

    def _setup_mouse_trigger(self) -> None:
        if self._mouse_listener is not None:
            self._mouse_listener.stop()
            self._mouse_listener = None
        if self.config.mouse_trigger_mode == "off":
            return
        listener = GlobalMouseListener(
            on_left_pressed=self._on_global_left_pressed,
            on_left_released=self._on_global_left_released,
            on_right_clicked=self._on_global_right_clicked,
            on_selection_captured=self._on_win_selection_captured,
        )
        if listener.start():
            self._mouse_listener = listener

    def _is_cursor_inside_own_ui(self) -> bool:
        if (
            QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None
        ):
            return True
        if self.popup.isVisible() and (
            self.popup.isActiveWindow()
            or self.popup.frameGeometry().contains(QCursor.pos())
        ):
            return True
        if self.quick_pill.isVisible() and (
            self.quick_pill.underMouse()
            or (IS_WINDOWS and self.quick_pill.frameGeometry().contains(QCursor.pos()))
        ):
            return True
        return False

    def _record_fresh_selection(self, text: str, from_selection_event: bool = False) -> bool:
        cleaned = text.strip()
        if not cleaned or len(cleaned) > 2000:
            return False
        if self._suppressed_copy_text is not None and cleaned == self._suppressed_copy_text:
            return False
        if cleaned != self._last_sel_text or from_selection_event:
            self._last_sel_text = cleaned
            self._sel_seq += 1
            self._last_sel_time = time.monotonic()
            return True
        return False

    def _on_primary_selection_changed(self) -> None:
        if self._is_cursor_inside_own_ui():
            return
        text = read_primary_selection_text(self._clipboard)
        self._record_fresh_selection(text, from_selection_event=True)

    def _on_win_selection_captured(self, text: str) -> None:
        """Receives freshly captured Windows 11 drag/double-click selection from background worker."""
        if not self._record_fresh_selection(text, from_selection_event=True):
            return
        # If the user already right-clicked just milliseconds ago while capture was in flight, show '译' now
        if (
            self.config.mouse_trigger_mode != "off"
            and time.monotonic() <= self._win_pending_right_click_until
            and not self._is_cursor_inside_own_ui()
        ):
            self._win_pending_right_click_until = 0.0
            self._last_handled_sel_text = self._last_sel_text
            self._last_handled_sel_seq = self._sel_seq
            self.quick_pill.show_for_text(self._last_sel_text)

    def _on_global_left_pressed(self) -> None:
        if self.quick_pill.isVisible():
            # Allow click on the '译' button to complete; hide if clicked elsewhere
            QTimer.singleShot(
                140,
                lambda: self.quick_pill.hide()
                if self.quick_pill.isVisible()
                and not (
                    self.quick_pill.underMouse()
                    or (IS_WINDOWS and self.quick_pill.frameGeometry().contains(QCursor.pos()))
                )
                else None,
            )

    def _on_global_left_released(self) -> None:
        self._last_left_release_time = time.monotonic()
        if self._is_cursor_inside_own_ui():
            return
        if not IS_WINDOWS:
            QTimer.singleShot(70, self._sync_primary_after_left_release)

    def _sync_primary_after_left_release(self) -> None:
        if self._is_cursor_inside_own_ui():
            return
        text = read_primary_selection_text(self._clipboard)
        self._record_fresh_selection(text, from_selection_event=False)

    def _on_global_right_clicked(self) -> None:
        if self.config.mouse_trigger_mode == "off":
            return
        if self._is_cursor_inside_own_ui():
            return

        if IS_WINDOWS:
            now = time.monotonic()
            # Use the exact text captured right after the user's drag/double-click (never stale clipboard!)
            has_fresh = (
                bool(self._last_sel_text)
                and (now - self._last_sel_time) <= 15.0
                and (
                    self._last_sel_text != self._last_handled_sel_text
                    or self._sel_seq != self._last_handled_sel_seq
                )
            )
            if not has_fresh:
                # If the user right-clicked very fast right after releasing drag, wait briefly for capture signal
                if (now - self._last_left_release_time) <= 0.6:
                    self._win_pending_right_click_until = now + 0.45
                return
            text = self._last_sel_text
        else:
            text = read_primary_selection_text(self._clipboard)
            if not text or len(text) > 2000:
                return
            if self._suppressed_copy_text is not None and text == self._suppressed_copy_text:
                return
            is_new_text = text != self._last_handled_sel_text
            is_new_seq = self._sel_seq != self._last_handled_sel_seq
            if not is_new_text and not is_new_seq:
                return

        self._last_handled_sel_text = text
        self._last_handled_sel_seq = self._sel_seq
        self.quick_pill.show_for_text(text)

    def _setup_single_instance_server(self) -> None:
        """Listen on localhost solely for single-instance wake (/show) and health checks."""
        self._bridge_signals = BridgeSignals()
        self._bridge_signals.show_window.connect(self.popup.show_empty)

        self._server = LocalBridgeServer(
            host=self.config.http_host,
            port=self.config.http_port,
            signals=self._bridge_signals,
            status_provider=lambda: {
                "status": "ok",
                "app": __app_name__,
                "version": __version__,
                "provider": self.config.provider,
                "target_lang": self.config.target_lang,
                "trigger": self.config.mouse_trigger_mode,
            },
        )
        try:
            self._server.start()
        except OSError as exc:
            if sys.stderr is not None:
                print(
                    f"[DeskTranslate] Warning: 无法监听 {self.config.http_host}:{self.config.http_port}: {exc}",
                    file=sys.stderr,
                )

    def _setup_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, lambda *_: self.quit())
        self._sig_timer = QTimer()
        self._sig_timer.start(300)
        self._sig_timer.timeout.connect(lambda: None)

    def _suppress_next_copy(self, text: str) -> None:
        self._suppressed_copy_text = text

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.popup.isVisible():
                self.popup.hide()
            else:
                self.popup.show_empty()

    def _select_provider_from_tray(self, provider_id: str) -> None:
        self.config.provider = provider_id
        self.config.save()
        self.popup.apply_config(self.config)

    def _toggle_right_click_trigger(self, checked: bool) -> None:
        self.config.mouse_trigger_mode = "right_click_menu" if checked else "off"
        self.config.save()
        self.quick_pill.hide()
        self._setup_mouse_trigger()

    def _on_provider_changed(self, provider_id: str) -> None:
        self.config.provider = provider_id
        self.config.save()
        self._sync_tray_checks()

    def _on_source_lang_changed(self, source_lang: str) -> None:
        self.config.source_lang = source_lang
        self.config.save()

    def _on_target_lang_changed(self, target_lang: str) -> None:
        self.config.target_lang = target_lang
        self.config.save()

    def _on_llm_profile_changed(self, profile_id: str) -> None:
        self.config.active_llm_profile_id = profile_id
        self.config.save()
        self.manager.update_config(self.config)

    def _on_theme_changed(self, theme: str) -> None:
        self.config.theme = theme
        self.config.save()
        self.quick_pill.apply_theme(theme)

    def _sync_tray_checks(self) -> None:
        for pid, act in self._provider_actions.items():
            act.setChecked(pid == self.config.provider)
        self._right_click_act.setChecked(self.config.mouse_trigger_mode != "off")

    def open_history(self) -> None:
        dlg = HistoryDialog(self.history, parent=self.popup)
        dlg.item_selected.connect(lambda txt: self.popup.show_and_translate(txt, near_cursor=False))
        dlg.exec_()

    def open_settings(self) -> None:
        old_autostart = self.config.autostart
        dlg = SettingsDialog(self.config, self.manager, parent=self.popup)
        if dlg.exec_():
            dlg.apply_to_config()
            self.config.save()
            self.manager.update_config(self.config)
            self.popup.apply_config(self.config)
            self.quick_pill.apply_theme(self.config.theme)
            self._sync_tray_checks()
            self._setup_mouse_trigger()
            if self.config.autostart != old_autostart:
                set_autostart(self.config.autostart)

    def run(self, show_startup_notice: bool = True) -> int:
        if show_startup_notice and self.tray.isSystemTrayAvailable():
            self.tray.showMessage(
                f"{__app_name__} 已在后台运行",
                "在任意应用选中文字后右键单击，点击弹出的「译」图标即可翻译。",
                QSystemTrayIcon.Information,
                3000,
            )
        return self.qt_app.exec_()

    def quit(self) -> None:
        if self._mouse_listener:
            self._mouse_listener.stop()
        self.quick_pill.hide()
        self.popup.stop_audio()
        self._server.stop()
        self.tray.hide()
        self.qt_app.quit()
