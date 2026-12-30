"""Cross-platform utilities for Windows 11 and Linux (paths, autostart, HiDPI, Win32 DWM & logs)."""

from __future__ import annotations

import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path


IS_WINDOWS = sys.platform == "win32"


def get_config_dir() -> Path:
    """Return OS-appropriate configuration directory."""
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "DeskTranslate"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "desk_translate"


def append_diagnostic_log(message: str) -> None:
    """Append a bounded diagnostic line to desktranslate.log without ever raising."""
    try:
        log_path = get_config_dir() / "desktranslate.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.stat().st_size > 262_144:
            # Trim older log entries to keep disk footprint tiny
            tail = log_path.read_text(encoding="utf-8", errors="ignore")[-65_536:]
            log_path.write_text(tail, encoding="utf-8")
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message.rstrip()}\n")
    except Exception:
        pass


def install_exception_logging() -> None:
    """Ensure PyInstaller --noconsole runs never crash on None stdout/stderr and record uncaught errors."""
    if sys.stdout is None:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            pass
    if sys.stderr is None:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            pass

    prev_excepthook = sys.excepthook

    def _sys_hook(exc_type, exc_value, exc_tb) -> None:
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        append_diagnostic_log(f"UNCAUGHT EXCEPTION:\n{formatted}")
        try:
            prev_excepthook(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = _sys_hook

    if hasattr(threading, "excepthook"):
        prev_thread_hook = threading.excepthook

        def _thread_hook(args) -> None:
            formatted = "".join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
            )
            t_name = getattr(args.thread, "name", "unknown")
            append_diagnostic_log(f"THREAD EXCEPTION ({t_name}):\n{formatted}")
            try:
                prev_thread_hook(args)
            except Exception:
                pass

        threading.excepthook = _thread_hook


def apply_windows_rounded_corners(hwnd: int) -> bool:
    """Ask Windows 11 DWM to apply native hardware-accelerated rounded corners & drop shadow.

    Eliminates the need for WS_EX_LAYERED (WA_TranslucentBackground) + software
    QGraphicsDropShadowEffect on Windows 11, which freezes Qt 5.15 backing stores
    when child widgets resize or toggle visibility.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        import ctypes

        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        pref = ctypes.c_int(2)
        hr = dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(pref),
            ctypes.sizeof(pref),
        )
        return hr == 0
    except Exception:
        return False


def bring_windows_hwnd_to_front(hwnd: int) -> bool:
    """Safely raise and activate a Win32 HWND without deadlocking across processes."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        user32.AllowSetForegroundWindow.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        HWND_TOPMOST = ctypes.c_void_p(-1)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040
        ASFW_ANY = 0xFFFFFFFF

        user32.AllowSetForegroundWindow(ASFW_ANY)
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        )
        return bool(user32.SetForegroundWindow(wintypes.HWND(hwnd)))
    except Exception:
        return False


def get_resource_path(relative_path: str) -> Path:
    """Resolve resource path both in source tree and PyInstaller bundle."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent / relative_path


def get_launch_command() -> str:
    """Return the command line used to launch DeskTranslate at login."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    entry = Path(__file__).resolve().parent.parent / "main.py"
    if IS_WINDOWS:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pythonw) if pythonw.exists() else sys.executable
        return f'"{exe}" "{entry}"'
    return f'"{sys.executable}" "{entry}"'


def set_autostart(enabled: bool) -> bool:
    """Enable or disable launch-at-login on Windows 11 or Linux."""
    if IS_WINDOWS:
        try:
            import winreg  # type: ignore[import-not-found]

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    winreg.SetValueEx(key, "DeskTranslate", 0, winreg.REG_SZ, get_launch_command())
                else:
                    try:
                        winreg.DeleteValue(key, "DeskTranslate")
                    except FileNotFoundError:
                        pass
            return True
        except Exception:
            return False

    # Linux XDG autostart
    desktop_file = Path.home() / ".config" / "autostart" / "desk-translate.desktop"
    try:
        if enabled:
            desktop_file.parent.mkdir(parents=True, exist_ok=True)
            desktop_file.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=DeskTranslate\n"
                "Comment=Desktop Translation Assistant\n"
                f"Exec={get_launch_command()}\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        elif desktop_file.exists():
            desktop_file.unlink()
        return True
    except Exception:
        return False
