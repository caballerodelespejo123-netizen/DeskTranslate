"""Native Windows 11 global hotkey listener using Win32 RegisterHotKey.

Zero external dependencies: uses ctypes + user32.dll so pressing Alt+T (or
Ctrl+Alt+T) in ANY Windows 11 application automatically copies the selected
text and opens DeskTranslate.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable

from PyQt5.QtCore import QObject, pyqtSignal


class WinHotkeySignals(QObject):
    triggered = pyqtSignal()


class WindowsGlobalHotkey:
    """Registers a system-wide hotkey on Windows 11 via Win32 RegisterHotKey."""

    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_SHIFT = 0x0004
    MOD_NOREPEAT = 0x4000
    WM_HOTKEY = 0x0312
    WM_QUIT = 0x0012

    def __init__(self, shortcut: str = "Alt+T", on_trigger: Callable[[], None] | None = None) -> None:
        self._shortcut = shortcut
        self._signals = WinHotkeySignals()
        if on_trigger:
            self._signals.triggered.connect(on_trigger)
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._running = False

    @classmethod
    def parse_shortcut(cls, shortcut: str) -> tuple[int, int]:
        """Parse strings like 'Alt+T', 'Ctrl+Alt+T', 'Ctrl+Shift+Q' into (mods, vk)."""
        parts = [p.strip().lower() for p in shortcut.split("+") if p.strip()]
        mods = cls.MOD_NOREPEAT
        vk = ord("T")
        for p in parts:
            if p in ("ctrl", "control"):
                mods |= cls.MOD_CONTROL
            elif p == "alt":
                mods |= cls.MOD_ALT
            elif p == "shift":
                mods |= cls.MOD_SHIFT
            elif len(p) == 1 and p.isalnum():
                vk = ord(p.upper())
            elif p.startswith("f") and p[1:].isdigit():
                fn = int(p[1:])
                if 1 <= fn <= 12:
                    vk = 0x70 + (fn - 1)
        return mods, vk

    def start(self) -> bool:
        if sys.platform != "win32" or self._running:
            return False
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if sys.platform != "win32" or not self._running:
            return
        self._running = False
        if self._thread_id:
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
            except Exception:
                pass

    def _run_loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        mods, vk = self.parse_shortcut(self._shortcut)
        hotkey_id = 1
        if not user32.RegisterHotKey(None, hotkey_id, mods, vk):
            self._running = False
            return

        msg = wintypes.MSG()
        try:
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == self.WM_HOTKEY and msg.wParam == hotkey_id:
                    self._simulate_copy()
                    self._signals.triggered.emit()
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnregisterHotKey(None, hotkey_id)

    @staticmethod
    def _simulate_copy() -> None:
        """Send Ctrl+C to grab currently highlighted text in the active Windows app."""
        try:
            import ctypes

            user32 = ctypes.windll.user32
            VK_CONTROL = 0x11
            VK_MENU = 0x12
            VK_C = 0x43
            KEYEVENTF_KEYUP = 0x0002

            # Release Alt if user is still holding it from Alt+T
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.04)
            user32.keybd_event(VK_CONTROL, 0, 0, 0)
            user32.keybd_event(VK_C, 0, 0, 0)
            time.sleep(0.03)
            user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.08)
        except Exception:
            pass
