"""Compact floating frosted '译' micro-button with accurate GNOME Wayland cursor probing."""

from __future__ import annotations

import os
import sys
from typing import Callable

from PyQt5.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QPainter
from PyQt5.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

from ..platform_utils import apply_windows_rounded_corners

_IS_WINDOWS = sys.platform == "win32"


def _needs_wayland_cursor_probe() -> bool:
    """Return True when running XWayland on a Wayland desktop where QCursor.pos() freezes over Wayland apps."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return False
    return bool(os.environ.get("WAYLAND_DISPLAY")) and os.environ.get("XDG_SESSION_TYPE") == "wayland"


class WaylandCursorProbe(QWidget):
    """Briefly maps a pure 32-bit ARGB alpha=0 surface (~45ms, zero pixels/zero flash)
    so Mutter sends wl_pointer.enter with the true live cursor coordinate under Wayland apps.
    """

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.ToolTip
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.X11BypassWindowManagerHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._callbacks: list[Callable[[QPoint], None]] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._finish_probe)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.transparent)

    def _virtual_desktop_rect(self) -> QRect:
        screens = QApplication.screens()
        if not screens:
            return QRect(0, 0, 1920, 1080)
        rect = QRect(screens[0].geometry())
        for scr in screens[1:]:
            rect = rect.united(scr.geometry())
        return rect

    def query_async(self, callback: Callable[[QPoint], None]) -> None:
        if not _needs_wayland_cursor_probe():
            callback(QCursor.pos())
            return
        self._callbacks.append(callback)
        if not self._timer.isActive():
            self.setGeometry(self._virtual_desktop_rect())
            self.show()
            self._timer.start(45)

    def _finish_probe(self) -> None:
        pos = QCursor.pos()
        self.hide()
        cbs = self._callbacks[:]
        self._callbacks.clear()
        for cb in cbs:
            try:
                cb(pos)
            except Exception:
                pass


class QuickTranslatePill(QWidget):
    """Minimal 28x28 floating '译' badge that appears right next to highlighted text."""

    translate_requested = pyqtSignal(str)

    def __init__(self, theme: str = "light") -> None:
        # On Windows 11, omit Qt.WindowDoesNotAcceptFocus while keeping WA_ShowWithoutActivating:
        # showing the '译' icon still never steals focus from the user's app, AND clicking it
        # legitimately grants DeskTranslate foreground activation rights for TranslatePopup!
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        if not _IS_WINDOWS:
            flags |= Qt.WindowDoesNotAcceptFocus
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        if not _IS_WINDOWS:
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._pending_text = ""
        self._probe: WaylandCursorProbe | None = (
            WaylandCursorProbe() if _needs_wayland_cursor_probe() else None
        )

        outer = QHBoxLayout(self)
        margin = 0 if _IS_WINDOWS else 6
        outer.setContentsMargins(margin, margin, margin, margin)
        outer.setSpacing(0)

        self._action_btn = QPushButton("译", self)
        self._action_btn.setObjectName("QuickPillBtn")
        self._action_btn.setFixedSize(28, 28)
        self._action_btn.setCursor(Qt.PointingHandCursor)
        self._action_btn.clicked.connect(self._on_clicked)

        if not _IS_WINDOWS:
            shadow = QGraphicsDropShadowEffect(self._action_btn)
            shadow.setBlurRadius(12)
            shadow.setOffset(0, 3)
            shadow.setColor(QColor(15, 23, 42, 70))
            self._action_btn.setGraphicsEffect(shadow)
        outer.addWidget(self._action_btn)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self.hide)

        self.apply_theme(theme)

    def apply_theme(self, theme: str) -> None:
        radius = "0px" if _IS_WINDOWS else "8px"
        if theme == "dark":
            self.setStyleSheet(
                f"""
                QPushButton#QuickPillBtn {{
                    background-color: #2563EB;
                    color: #FFFFFF;
                    border: 1px solid #60A5FA;
                    border-radius: {radius};
                    font-family: "Inter", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
                    font-size: 13px;
                    font-weight: 700;
                    padding: 0px;
                }}
                QPushButton#QuickPillBtn:hover {{
                    background-color: #3B82F6;
                }}
                """
            )
        else:
            self.setStyleSheet(
                f"""
                QPushButton#QuickPillBtn {{
                    background-color: #2563EB;
                    color: #FFFFFF;
                    border: 1px solid #1D4ED8;
                    border-radius: {radius};
                    font-family: "Inter", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif;
                    font-size: 13px;
                    font-weight: 700;
                    padding: 0px;
                }}
                QPushButton#QuickPillBtn:hover {{
                    background-color: #1D4ED8;
                }}
                """
            )

    def probe_cursor_async(self, callback: Callable[[QPoint], None]) -> None:
        """Query the live pointer coordinate (works over native Wayland windows too)."""
        if self._probe is not None:
            self._probe.query_async(callback)
        else:
            callback(QCursor.pos())

    def show_for_text(
        self,
        text: str,
        timeout_ms: int = 4000,
        cursor_pos: QPoint | None = None,
    ) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self._pending_text = cleaned
        preview = cleaned.replace("\n", " ")
        if len(preview) > 24:
            preview = preview[:23] + "…"
        self._action_btn.setToolTip(f"翻译「{preview}」")

        if cursor_pos is not None:
            self._place_and_show(cursor_pos, timeout_ms)
        elif self._probe is not None:
            self._probe.query_async(lambda pos: self._place_and_show(pos, timeout_ms))
        else:
            self._place_and_show(QCursor.pos(), timeout_ms)

    def _place_and_show(self, cursor: QPoint, timeout_ms: int) -> None:
        self.adjustSize()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = self.width()
        h = self.height()

        # Place right beside & slightly above the end of the highlighted text
        x = cursor.x() + 10
        y = cursor.y() - h - 2
        if x + w > geo.right():
            x = max(geo.left() + 6, cursor.x() - w - 10)
        if y < geo.top() + 6:
            y = min(geo.bottom() - h - 6, cursor.y() + 14)

        self.move(x, y)
        self.show()
        if _IS_WINDOWS:
            apply_windows_rounded_corners(int(self.winId()))
        self.raise_()
        self._auto_hide_timer.start(timeout_ms)

    def _on_clicked(self) -> None:
        self._auto_hide_timer.stop()
        text = self._pending_text
        self.hide()
        if text:
            self.translate_requested.emit(text)
