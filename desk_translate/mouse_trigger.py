"""Cross-platform global mouse listener for desktop-wide right-click quick translation.

- Linux (Wayland & X11): Zero-dependency pure stdlib reader for /dev/input/event*
  mouse/touchpad devices (works whenever user belongs to the `input` group, across
  ALL native Wayland, XWayland, Electron, Qt, GTK, and terminal applications).
- Windows 11: Native Win32 WH_MOUSE_LL low-level mouse hook via ctypes.
"""

from __future__ import annotations

import glob
import os
import select
import struct
import sys
import threading
from typing import Callable

from PyQt5.QtCore import QObject, pyqtSignal


# Linux input-event-codes.h constants
_EV_KEY = 0x01
_BTN_LEFT = 0x110    # 272
_BTN_RIGHT = 0x111   # 273
_BTN_MIDDLE = 0x112  # 274

# Linux struct input_event: { struct timeval time; __u16 type; __u16 code; __s32 value; }
_INPUT_EVENT_FMT = "llHHI"
_INPUT_EVENT_SIZE = struct.calcsize(_INPUT_EVENT_FMT)


def _caps_has_key(caps_text: str, key_code: int) -> bool:
    """Parse Linux sysfs hex bitmask (MSB word first) and test bit `key_code`."""
    bits = 0
    word_bits = 64 if sys.maxsize > 2**32 else 32
    for word in caps_text.strip().split():
        try:
            bits = (bits << word_bits) | int(word, 16)
        except ValueError:
            return False
    return bool(bits & (1 << key_code))


def find_linux_mouse_devices() -> list[str]:
    """Return readable /dev/input/event* paths that expose both BTN_LEFT and BTN_RIGHT."""
    devices: list[str] = []
    for sys_ev in sorted(glob.glob("/sys/class/input/event*")):
        key_cap_path = os.path.join(sys_ev, "device", "capabilities", "key")
        if not os.path.exists(key_cap_path):
            continue
        try:
            caps = open(key_cap_path, "r", encoding="utf-8").read()
        except OSError:
            continue
        if _caps_has_key(caps, _BTN_LEFT) and _caps_has_key(caps, _BTN_RIGHT):
            dev_path = os.path.join("/dev/input", os.path.basename(sys_ev))
            if os.access(dev_path, os.R_OK):
                devices.append(dev_path)
    return devices


class MouseTriggerSignals(QObject):
    left_pressed = pyqtSignal()
    left_released = pyqtSignal()
    right_clicked = pyqtSignal()
    middle_clicked = pyqtSignal()


class GlobalMouseListener:
    """Listens globally for left-button presses/releases and right/middle clicks across all desktop apps."""

    def __init__(
        self,
        on_left_pressed: Callable[[], None] | None = None,
        on_left_released: Callable[[], None] | None = None,
        on_right_clicked: Callable[[], None] | None = None,
        on_middle_clicked: Callable[[], None] | None = None,
    ) -> None:
        self._signals = MouseTriggerSignals()
        if on_left_pressed:
            self._signals.left_pressed.connect(on_left_pressed)
        if on_left_released:
            self._signals.left_released.connect(on_left_released)
        if on_right_clicked:
            self._signals.right_clicked.connect(on_right_clicked)
        if on_middle_clicked:
            self._signals.middle_clicked.connect(on_middle_clicked)

        self._running = False
        self._thread: threading.Thread | None = None
        self._win_thread_id: int = 0
        self._active_devices: list[str] = []

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_devices(self) -> list[str]:
        return list(self._active_devices)

    def start(self) -> bool:
        if self._running:
            return True
        if sys.platform.startswith("linux"):
            devs = find_linux_mouse_devices()
            if not devs:
                return False
            self._active_devices = devs
            self._running = True
            self._thread = threading.Thread(
                target=self._run_linux_evdev_loop,
                args=(devs,),
                daemon=True,
                name="DeskTranslateMouseHook",
            )
            self._thread.start()
            return True
        if sys.platform == "win32":
            self._running = True
            self._thread = threading.Thread(
                target=self._run_win32_mouse_hook,
                daemon=True,
                name="DeskTranslateMouseHook",
            )
            self._thread.start()
            return True
        return False

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if sys.platform == "win32" and self._win_thread_id:
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(self._win_thread_id, 0x0012, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.6)
        self._thread = None

    def _run_linux_evdev_loop(self, dev_paths: list[str]) -> None:
        fds: list[int] = []
        for path in dev_paths:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                fds.append(fd)
            except OSError:
                continue
        if not fds:
            self._running = False
            return

        try:
            while self._running:
                try:
                    readable, _, _ = select.select(fds, [], [], 0.25)
                except (OSError, ValueError):
                    break
                for fd in readable:
                    try:
                        chunk = os.read(fd, _INPUT_EVENT_SIZE * 16)
                    except BlockingIOError:
                        continue
                    except OSError:
                        continue
                    offset = 0
                    total = len(chunk)
                    while offset + _INPUT_EVENT_SIZE <= total:
                        _, _, ev_type, code, value = struct.unpack_from(
                            _INPUT_EVENT_FMT, chunk, offset
                        )
                        offset += _INPUT_EVENT_SIZE
                        # value == 1 => pressed; value == 0 => released
                        if ev_type == _EV_KEY:
                            if value == 1 and code == _BTN_LEFT:
                                self._signals.left_pressed.emit()
                            elif value == 0:
                                if code == _BTN_LEFT:
                                    self._signals.left_released.emit()
                                elif code == _BTN_RIGHT:
                                    self._signals.right_clicked.emit()
                                elif code == _BTN_MIDDLE:
                                    self._signals.middle_clicked.emit()
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def _run_win32_mouse_hook(self) -> None:
        """Install Win32 WH_MOUSE_LL hook to observe mouse button releases globally."""
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            self._win_thread_id = kernel32.GetCurrentThreadId()

            WH_MOUSE_LL = 14
            WM_LBUTTONDOWN = 0x0201
            WM_LBUTTONUP = 0x0202
            WM_RBUTTONUP = 0x0205
            WM_MBUTTONUP = 0x0208

            HOOKPROC = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
            )

            @HOOKPROC
            def low_level_mouse_proc(nCode, wParam, lParam):
                if nCode >= 0:
                    if wParam == WM_LBUTTONDOWN:
                        self._signals.left_pressed.emit()
                    elif wParam == WM_LBUTTONUP:
                        self._signals.left_released.emit()
                    elif wParam == WM_RBUTTONUP:
                        self._signals.right_clicked.emit()
                    elif wParam == WM_MBUTTONUP:
                        self._signals.middle_clicked.emit()
                return user32.CallNextHookEx(None, nCode, wParam, lParam)

            hook = user32.SetWindowsHookExW(WH_MOUSE_LL, low_level_mouse_proc, None, 0)
            if not hook:
                self._running = False
                return

            msg = wintypes.MSG()
            try:
                while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            finally:
                user32.UnhookWindowsHookEx(hook)
        except Exception:
            self._running = False
