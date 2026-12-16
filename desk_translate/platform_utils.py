"""Cross-platform utilities for Windows 11 and Linux (paths, autostart, HiDPI)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


IS_WINDOWS = sys.platform == "win32"


def get_config_dir() -> Path:
    """Return OS-appropriate configuration directory."""
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "DeskTranslate"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "desk_translate"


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
