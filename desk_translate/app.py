"""Main application controller, system tray, and clipboard listener."""

from __future__ import annotations

import shutil
import signal
import subprocess
import sys
import time

from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QClipboard
from PyQt5.QtWidgets import QAction, QActionGroup, QApplication, QMenu, QSystemTrayIcon

from . import __app_name__, __version__
from .config import AppConfig
from .history import HistoryStore
from .platform_utils import IS_WINDOWS, set_autostart
from .server import BridgeSignals, LocalBridgeServer
from .translators import TranslationManager
from .ui import HistoryDialog, SettingsDialog, TranslatePopup, create_app_icon
from .win_hotkey import WindowsGlobalHotkey


def read_system_selection_text(clipboard: QClipboard) -> str:
    """Read highlighted primary selection first, falling back to clipboard."""
    # 1. Try Qt PRIMARY selection
    if clipboard.supportsSelection():
        primary = clipboard.text(QClipboard.Selection).strip()
        if primary:
            return primary

    # 2. Try wl-paste (Wayland) or xclip (X11/XWayland) for PRIMARY selection
    for cmd in (
        ["wl-paste", "--primary", "--no-newline"],
        ["xclip", "-o", "-selection", "primary"],
    ):
        if shutil.which(cmd[0]):
            try:
                out = subprocess.check_output(cmd, timeout=0.6, stderr=subprocess.DEVNULL)
                text = out.decode("utf-8", errors="ignore").strip()
                if text:
                    return text
            except Exception:
                pass

    # 3. Fallback to standard clipboard
    return clipboard.text(QClipboard.Clipboard).strip()


class DeskTranslateApp:
    """Coordinates tray icon, popup window, clipboard trigger, and HTTP bridge."""

    def __init__(self, argv: list[str]) -> None:
        self.qt_app = QApplication(argv)
        self.qt_app.setApplicationName(__app_name__)
        self.qt_app.setQuitOnLastWindowClosed(False)

        self.icon = create_app_icon()
        self.qt_app.setWindowIcon(self.icon)

        self.config = AppConfig.load()
        self.manager = TranslationManager(self.config)
        self.history = HistoryStore()
        self._win_hotkey: WindowsGlobalHotkey | None = None

        self._suppressed_copy_text: str | None = None
        self._last_clip_text: str = ""
        self._last_clip_time: float = 0.0

        self.popup = TranslatePopup(
            config=self.config,
            manager=self.manager,
            history_store=self.history,
            on_copy_suppress=self._suppress_next_copy,
        )
        self.popup.open_settings_requested.connect(self.open_settings)
        self.popup.open_history_requested.connect(self.open_history)
        self.popup.provider_changed.connect(self._on_provider_changed)
        self.popup.source_lang_changed.connect(self._on_source_lang_changed)
        self.popup.target_lang_changed.connect(self._on_target_lang_changed)
        self.popup.llm_profile_changed.connect(self._on_llm_profile_changed)
        self.popup.theme_changed.connect(self._on_theme_changed)

        self._setup_tray()
        self._setup_clipboard_watcher()
        self._setup_bridge_server()
        self._setup_windows_hotkey()
        self._setup_signal_handlers()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon, self.qt_app)
        self.tray.setToolTip(f"{__app_name__} 桌面翻译助手")

        menu = QMenu()

        open_act = QAction("打开翻译窗口", menu)
        open_act.triggered.connect(self.popup.show_empty)
        menu.addAction(open_act)

        sel_act = QAction("翻译当前选中 / 剪贴板", menu)
        sel_act.triggered.connect(self.translate_current_selection)
        menu.addAction(sel_act)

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

        # Clipboard trigger submenu
        clip_menu = QMenu("剪贴板触发模式", menu)
        self._clip_group = QActionGroup(clip_menu)
        self._clip_group.setExclusive(True)
        self._clip_actions: dict[str, QAction] = {}
        for mode, label in (
            ("double_copy", "双按 Ctrl+C 翻译（推荐）"),
            ("single_copy", "单次复制自动翻译"),
            ("off", "关闭剪贴板监听"),
        ):
            act = QAction(label, clip_menu, checkable=True)
            act.setChecked(self.config.clipboard_mode == mode)
            act.triggered.connect(
                lambda checked, m=mode: self._set_clipboard_mode(m)
            )
            self._clip_group.addAction(act)
            clip_menu.addAction(act)
            self._clip_actions[mode] = act
        menu.addMenu(clip_menu)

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

    def _setup_clipboard_watcher(self) -> None:
        self._clipboard = self.qt_app.clipboard()
        self._clipboard.dataChanged.connect(self._on_clipboard_changed)

    def _setup_bridge_server(self) -> None:
        self._bridge_signals = BridgeSignals()
        self._bridge_signals.translate_text.connect(self._on_bridge_translate)
        self._bridge_signals.translate_selection.connect(self.translate_current_selection)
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
            },
        )
        try:
            self._server.start()
        except OSError as exc:
            print(
                f"[DeskTranslate] Warning: 无法监听 {self.config.http_host}:{self.config.http_port}: {exc}",
                file=sys.stderr,
            )

    def _setup_windows_hotkey(self) -> None:
        if not IS_WINDOWS:
            return
        if self._win_hotkey:
            self._win_hotkey.stop()
        self._win_hotkey = WindowsGlobalHotkey(
            shortcut=self.config.win_global_hotkey,
            on_trigger=self.translate_current_selection,
        )
        self._win_hotkey.start()

    def _setup_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, lambda *_: self.quit())
        # Periodic timer lets Python handle SIGINT promptly while Qt event loop runs.
        self._sig_timer = QTimer()
        self._sig_timer.start(300)
        self._sig_timer.timeout.connect(lambda: None)

    def _suppress_next_copy(self, text: str) -> None:
        self._suppressed_copy_text = text

    def _on_clipboard_changed(self) -> None:
        mode = self.config.clipboard_mode
        if mode == "off":
            return

        text = self._clipboard.text(QClipboard.Clipboard).strip()
        if not text or len(text) > 5000:
            return

        if self._suppressed_copy_text is not None and text == self._suppressed_copy_text:
            self._suppressed_copy_text = None
            return

        now = time.monotonic()
        if mode == "single_copy":
            self._last_clip_text = text
            self._last_clip_time = now
            self.popup.show_and_translate(text, near_cursor=True)
            return

        # double_copy mode: same text copied twice within interval
        interval_sec = self.config.double_copy_interval_ms / 1000.0
        if text == self._last_clip_text and (now - self._last_clip_time) <= interval_sec:
            self._last_clip_time = 0.0
            self.popup.show_and_translate(text, near_cursor=True)
        else:
            self._last_clip_text = text
            self._last_clip_time = now

    def _on_bridge_translate(self, text: str, provider_override: str) -> None:
        if provider_override and provider_override != self.config.provider:
            self.config.provider = provider_override
            self.popup.apply_config(self.config)
            self._sync_tray_checks()
        self.popup.show_and_translate(text, near_cursor=True)

    def translate_current_selection(self) -> None:
        text = read_system_selection_text(self._clipboard)
        if text:
            self.popup.show_and_translate(text, near_cursor=True)
        else:
            self.popup.show_empty()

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

    def _set_clipboard_mode(self, mode: str) -> None:
        self.config.clipboard_mode = mode
        self.config.save()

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

    def _sync_tray_checks(self) -> None:
        for pid, act in self._provider_actions.items():
            act.setChecked(pid == self.config.provider)
        for mode, act in self._clip_actions.items():
            act.setChecked(mode == self.config.clipboard_mode)

    def open_history(self) -> None:
        dlg = HistoryDialog(self.history, parent=self.popup)
        dlg.item_selected.connect(lambda txt: self.popup.show_and_translate(txt, near_cursor=False))
        dlg.exec_()

    def open_settings(self) -> None:
        old_hotkey = self.config.win_global_hotkey
        old_autostart = self.config.autostart
        dlg = SettingsDialog(self.config, self.manager, parent=self.popup)
        if dlg.exec_():
            dlg.apply_to_config()
            self.config.save()
            self.manager.update_config(self.config)
            self.popup.apply_config(self.config)
            self._sync_tray_checks()
            if self.config.autostart != old_autostart:
                set_autostart(self.config.autostart)
            if IS_WINDOWS and self.config.win_global_hotkey != old_hotkey:
                self._setup_windows_hotkey()

    def run(self, show_startup_notice: bool = True) -> int:
        if show_startup_notice and self.tray.isSystemTrayAvailable():
            hotkey_hint = (
                f"选中文字按 {self.config.win_global_hotkey} 或双按 Ctrl+C 即可翻译；"
                if IS_WINDOWS
                else "其他应用可双按 Ctrl+C 或按全局快捷键触发；"
            )
            self.tray.showMessage(
                f"{__app_name__} 已在后台运行",
                f"浏览器内右键选中文字即可翻译；{hotkey_hint}\n"
                f"本地服务端口: {self.config.http_port}",
                QSystemTrayIcon.Information,
                3000,
            )
        return self.qt_app.exec_()

    def quit(self) -> None:
        if self._win_hotkey:
            self._win_hotkey.stop()
        self.popup.stop_audio()
        self._server.stop()
        self.tray.hide()
        self.qt_app.quit()
