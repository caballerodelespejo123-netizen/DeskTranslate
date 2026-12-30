"""Cross-platform global mouse listener & Windows 11 non-blocking selection capture.

- Linux (Wayland & X11): Zero-dependency pure stdlib reader for /dev/input/event*
  mouse/touchpad devices (works whenever user belongs to the `input` group).
- Windows 11: Deadlock-free GetAsyncKeyState + GetCursorPos 60Hz poller (ZERO
  WH_MOUSE_LL OS hook, so it can NEVER freeze the mouse or deadlock Qt's GUI
  thread!) paired with properly-typed 64-bit Win32 SendInput +
  GetClipboardSequenceNumber verification so stale clipboard text is NEVER shown.
"""

from __future__ import annotations

import glob
import math
import os
import select
import struct
import sys
import threading
import time
from typing import Callable

from PyQt5.QtCore import QObject, Qt, pyqtSignal


# Linux input-event-codes.h constants
_EV_KEY = 0x01
_BTN_LEFT = 0x110    # 272
_BTN_RIGHT = 0x111   # 273
_BTN_MIDDLE = 0x112  # 274

# Linux struct input_event: { struct timeval time; __u16 type; __u16 code; __s32 value; }
_INPUT_EVENT_FMT = "llHHI"
_INPUT_EVENT_SIZE = struct.calcsize(_INPUT_EVENT_FMT)

# Drag / double-click thresholds for Windows 11 selection gesture detection
_WIN_DRAG_MIN_PX = 8.0
_WIN_DBLCLICK_MAX_SEC = 0.45
_WIN_DBLCLICK_MAX_PX = 12.0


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


def is_selection_gesture(
    down_pos: tuple[int, int],
    up_pos: tuple[int, int],
    prev_up_pos: tuple[int, int] | None,
    prev_up_time: float,
    now: float,
) -> bool:
    """Return True if a left-button release looks like a text drag or double-click."""
    drag_dist = math.hypot(up_pos[0] - down_pos[0], up_pos[1] - down_pos[1])
    if drag_dist >= _WIN_DRAG_MIN_PX:
        return True
    if prev_up_pos is not None and 0.0 < (now - prev_up_time) <= _WIN_DBLCLICK_MAX_SEC:
        dbl_dist = math.hypot(up_pos[0] - prev_up_pos[0], up_pos[1] - prev_up_pos[1])
        if dbl_dist <= _WIN_DBLCLICK_MAX_PX:
            return True
    return False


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


class _Win32API:
    """Explicitly 64-bit-safe Win32 ctypes bindings for polling & clipboard capture."""

    VK_LBUTTON = 0x01
    VK_RBUTTON = 0x02
    VK_MBUTTON = 0x04
    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    VK_C = 0x43

    CF_UNICODETEXT = 13
    CF_HDROP = 15
    CF_BITMAP = 2
    CF_DIB = 8
    GMEM_MOVEABLE = 0x0002

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.wintypes = wintypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", wintypes.WORD),
                ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", ctypes.c_long),
                ("dy", ctypes.c_long),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [
                ("uMsg", wintypes.DWORD),
                ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD),
            ]

        class _INPUTUNION(ctypes.Union):
            _fields_ = [
                ("ki", KEYBDINPUT),
                ("mi", MOUSEINPUT),
                ("hi", HARDWAREINPUT),
            ]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("_u",)
            _fields_ = [("type", wintypes.DWORD), ("_u", _INPUTUNION)]

        self.POINT = POINT
        self.KEYBDINPUT = KEYBDINPUT
        self.INPUT = INPUT

        self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user32.GetAsyncKeyState.restype = ctypes.c_short

        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        self.user32.GetCursorPos.restype = wintypes.BOOL

        self.user32.GetForegroundWindow.argtypes = []
        self.user32.GetForegroundWindow.restype = wintypes.HWND

        self.user32.WindowFromPoint.argtypes = [POINT]
        self.user32.WindowFromPoint.restype = wintypes.HWND

        self.user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        self.user32.GetClipboardSequenceNumber.argtypes = []
        self.user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

        self.user32.OpenClipboard.argtypes = [wintypes.HWND]
        self.user32.OpenClipboard.restype = wintypes.BOOL

        self.user32.CloseClipboard.argtypes = []
        self.user32.CloseClipboard.restype = wintypes.BOOL

        self.user32.EmptyClipboard.argtypes = []
        self.user32.EmptyClipboard.restype = wintypes.BOOL

        self.user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        self.user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

        self.user32.GetClipboardData.argtypes = [wintypes.UINT]
        self.user32.GetClipboardData.restype = wintypes.HANDLE

        self.user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        self.user32.SetClipboardData.restype = wintypes.HANDLE

        self.user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
        self.user32.SendInput.restype = wintypes.UINT

        self.kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        self.kernel32.GlobalAlloc.restype = wintypes.HGLOBAL

        self.kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalLock.restype = ctypes.c_void_p

        self.kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalUnlock.restype = wintypes.BOOL

        self.kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalFree.restype = wintypes.HGLOBAL

    def is_key_down(self, vk: int) -> bool:
        return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

    def cursor_pos(self) -> tuple[int, int]:
        pt = self.POINT()
        if self.user32.GetCursorPos(self.ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
        return (0, 0)

    def foreground_pid(self) -> int:
        hwnd = self.user32.GetForegroundWindow()
        if not hwnd:
            return 0
        pid = self.wintypes.DWORD(0)
        self.user32.GetWindowThreadProcessId(hwnd, self.ctypes.byref(pid))
        return int(pid.value)

    def cursor_window_pid(self) -> int:
        """Return PID owning the top-level or child window directly under the cursor."""
        pt = self.POINT()
        if not self.user32.GetCursorPos(self.ctypes.byref(pt)):
            return 0
        hwnd = self.user32.WindowFromPoint(pt)
        if not hwnd:
            return 0
        pid = self.wintypes.DWORD(0)
        self.user32.GetWindowThreadProcessId(hwnd, self.ctypes.byref(pid))
        return int(pid.value)

    def is_own_process_active(self, own_pid: int) -> bool:
        """Return True if DeskTranslate owns either the foreground window or the window under cursor."""
        return self.foreground_pid() == own_pid or self.cursor_window_pid() == own_pid

    def any_modifier_down(self) -> bool:
        return any(
            self.is_key_down(vk)
            for vk in (
                self.VK_CONTROL,
                self.VK_MENU,
                self.VK_SHIFT,
                self.VK_LWIN,
                self.VK_RWIN,
            )
        )

    def _open_clipboard_retry(self, attempts: int = 6) -> bool:
        for _ in range(attempts):
            if self.user32.OpenClipboard(None):
                return True
            time.sleep(0.01)
        return False

    def read_clipboard_text(self) -> tuple[str | None, bool]:
        """Return (text_or_None, is_non_text_payload)."""
        if not self._open_clipboard_retry():
            return None, False
        try:
            has_non_text = bool(
                self.user32.IsClipboardFormatAvailable(self.CF_HDROP)
                or self.user32.IsClipboardFormatAvailable(self.CF_BITMAP)
                or self.user32.IsClipboardFormatAvailable(self.CF_DIB)
            )
            if not self.user32.IsClipboardFormatAvailable(self.CF_UNICODETEXT):
                return None, has_non_text
            handle = self.user32.GetClipboardData(self.CF_UNICODETEXT)
            if not handle:
                return None, has_non_text
            ptr = self.kernel32.GlobalLock(handle)
            if not ptr:
                return None, has_non_text
            try:
                text = self.ctypes.wstring_at(ptr)
                return text, has_non_text
            finally:
                self.kernel32.GlobalUnlock(handle)
        finally:
            self.user32.CloseClipboard()

    def write_clipboard_text(self, text: str) -> bool:
        encoded = (text + "\x00").encode("utf-16-le")
        if not self._open_clipboard_retry():
            return False
        try:
            if not self.user32.EmptyClipboard():
                return False
            hmem = self.kernel32.GlobalAlloc(self.GMEM_MOVEABLE, len(encoded))
            if not hmem:
                return False
            ptr = self.kernel32.GlobalLock(hmem)
            if not ptr:
                self.kernel32.GlobalFree(hmem)
                return False
            try:
                self.ctypes.memmove(ptr, encoded, len(encoded))
            finally:
                self.kernel32.GlobalUnlock(hmem)
            if not self.user32.SetClipboardData(self.CF_UNICODETEXT, hmem):
                self.kernel32.GlobalFree(hmem)
                return False
            return True
        finally:
            self.user32.CloseClipboard()

    def send_ctrl_c(self) -> None:
        arr = (self.INPUT * 4)()
        specs = (
            (self.VK_CONTROL, 0),
            (self.VK_C, 0),
            (self.VK_C, self.KEYEVENTF_KEYUP),
            (self.VK_CONTROL, self.KEYEVENTF_KEYUP),
        )
        for i, (vk, flags) in enumerate(specs):
            arr[i].type = self.INPUT_KEYBOARD
            arr[i].ki = self.KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
        self.user32.SendInput(4, self.ctypes.byref(arr), self.ctypes.sizeof(self.INPUT))

    def capture_selected_text(self, own_pid: int) -> str:
        """Copy currently highlighted text in the foreground Windows app safely.

        Uses GetClipboardSequenceNumber to guarantee stale clipboard text is NEVER
        returned, ignores Explorer file copies (CF_HDROP), and restores the user's
        previous plain-text clipboard so Ctrl+C contents are preserved.
        """
        if self.is_own_process_active(own_pid):
            return ""
        if self.any_modifier_down():
            return ""

        old_text, old_has_non_text = self.read_clipboard_text()
        seq_before = self.user32.GetClipboardSequenceNumber()

        self.send_ctrl_c()

        changed = False
        deadline = time.monotonic() + 0.18
        while time.monotonic() < deadline:
            if self.user32.GetClipboardSequenceNumber() != seq_before:
                changed = True
                break
            time.sleep(0.012)

        if not changed:
            return ""

        new_text, new_has_non_text = self.read_clipboard_text()
        # Ignore file/image copies (e.g., dragging/selecting a file in Windows Explorer)
        if new_has_non_text:
            return ""

        cleaned = (new_text or "").strip()
        if old_text is not None and not old_has_non_text and old_text != new_text:
            # Restore user's original plain-text clipboard asynchronously without clutter
            self.write_clipboard_text(old_text)

        if not cleaned or len(cleaned) > 2000:
            return ""
        return cleaned


class MouseTriggerSignals(QObject):
    left_pressed = pyqtSignal()
    left_released = pyqtSignal()
    right_clicked = pyqtSignal()
    middle_clicked = pyqtSignal()
    selection_captured = pyqtSignal(str)  # Windows 11 fresh selection captured in background


class GlobalMouseListener:
    """Listens globally for mouse gestures across all desktop apps without OS input deadlocks."""

    def __init__(
        self,
        on_left_pressed: Callable[[], None] | None = None,
        on_left_released: Callable[[], None] | None = None,
        on_right_clicked: Callable[[], None] | None = None,
        on_middle_clicked: Callable[[], None] | None = None,
        on_selection_captured: Callable[[str], None] | None = None,
    ) -> None:
        self._signals = MouseTriggerSignals()
        if on_left_pressed:
            self._signals.left_pressed.connect(on_left_pressed, Qt.QueuedConnection)
        if on_left_released:
            self._signals.left_released.connect(on_left_released, Qt.QueuedConnection)
        if on_right_clicked:
            self._signals.right_clicked.connect(on_right_clicked, Qt.QueuedConnection)
        if on_middle_clicked:
            self._signals.middle_clicked.connect(on_middle_clicked, Qt.QueuedConnection)
        if on_selection_captured:
            self._signals.selection_captured.connect(on_selection_captured, Qt.QueuedConnection)

        self._running = False
        self._thread: threading.Thread | None = None
        self._capture_lock = threading.Lock()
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
                name="DeskTranslateMouseLinux",
            )
            self._thread.start()
            return True
        if sys.platform == "win32":
            self._running = True
            self._thread = threading.Thread(
                target=self._run_win32_poll_loop,
                daemon=True,
                name="DeskTranslateMouseWin32",
            )
            self._thread.start()
            return True
        return False

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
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

    def _run_win32_poll_loop(self) -> None:
        """Deadlock-free 60Hz Win32 mouse state poller (zero WH_MOUSE_LL hooks)."""
        try:
            api = _Win32API()
        except Exception:
            self._running = False
            return

        own_pid = os.getpid()
        prev_left = api.is_key_down(api.VK_LBUTTON)
        prev_right = api.is_key_down(api.VK_RBUTTON)
        prev_mid = api.is_key_down(api.VK_MBUTTON)

        left_down_pos = (0, 0)
        prev_up_pos: tuple[int, int] | None = None
        prev_up_time = 0.0
        capture_gen = 0

        def _capture_async(my_gen: int) -> None:
            time.sleep(0.045)
            with self._capture_lock:
                if not self._running or my_gen != capture_gen:
                    return
                try:
                    text = api.capture_selected_text(own_pid)
                    if text and self._running and my_gen == capture_gen:
                        self._signals.selection_captured.emit(text)
                except Exception:
                    pass

        while self._running:
            try:
                cur_left = api.is_key_down(api.VK_LBUTTON)
                cur_right = api.is_key_down(api.VK_RBUTTON)
                cur_mid = api.is_key_down(api.VK_MBUTTON)

                if cur_left and not prev_left:
                    left_down_pos = api.cursor_pos()
                    self._signals.left_pressed.emit()
                elif not cur_left and prev_left:
                    up_pos = api.cursor_pos()
                    now = time.monotonic()
                    self._signals.left_released.emit()
                    if (
                        not api.is_own_process_active(own_pid)
                        and is_selection_gesture(
                            left_down_pos, up_pos, prev_up_pos, prev_up_time, now
                        )
                    ):
                        capture_gen += 1
                        threading.Thread(
                            target=_capture_async,
                            args=(capture_gen,),
                            daemon=True,
                            name="DeskTranslateWinCapture",
                        ).start()
                    prev_up_pos = up_pos
                    prev_up_time = now

                if not cur_right and prev_right:
                    if not api.is_own_process_active(own_pid):
                        self._signals.right_clicked.emit()

                if not cur_mid and prev_mid:
                    if not api.is_own_process_active(own_pid):
                        self._signals.middle_clicked.emit()

                prev_left = cur_left
                prev_right = cur_right
                prev_mid = cur_mid
            except Exception:
                pass
            time.sleep(0.015)
