#!/usr/bin/env python3
"""Entry point for DeskTranslate background desktop translator (Win11 & Linux)."""

from __future__ import annotations

import argparse
import sys
import urllib.request

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from desk_translate.app import DeskTranslateApp
from desk_translate.config import AppConfig
from desk_translate.platform_utils import install_exception_logging


def _wake_existing_instance(config: AppConfig) -> bool:
    """If another DeskTranslate instance is already running, wake its window."""
    url = f"http://{config.http_host}:{config.http_port}/show"
    req = urllib.request.Request(url, data=b"{}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> int:
    install_exception_logging()
    # Enable crisp HiDPI scaling on Windows 11 (125% / 150% / 200% displays)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    parser = argparse.ArgumentParser(description="DeskTranslate 桌面辅助翻译工具")
    parser.add_argument(
        "--show",
        action="store_true",
        help="启动后立即显示翻译窗口",
    )
    parser.add_argument(
        "--no-notice",
        action="store_true",
        help="启动时不显示系统托盘气泡通知",
    )
    args, qt_args = parser.parse_known_args()

    cfg = AppConfig.load()
    if _wake_existing_instance(cfg):
        return 0

    app = DeskTranslateApp([sys.argv[0], *qt_args])
    if args.show:
        app.popup.show_empty()
    return app.run(show_startup_notice=not args.no_notice)


if __name__ == "__main__":
    raise SystemExit(main())
