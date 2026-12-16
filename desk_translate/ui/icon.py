"""Programmatic icon generation for tray and window."""

from __future__ import annotations

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPixmap


def create_app_icon(size: int = 64) -> QIcon:
    """Create a crisp rounded-square translation icon."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#3B82F6"))
    grad.setColorAt(1.0, QColor("#6366F1"))

    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    painter.setBrush(grad)
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(rect, size * 0.22, size * 0.22)

    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Noto Sans CJK SC", int(size * 0.46), QFont.Bold)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignCenter, "译")
    painter.end()

    return QIcon(pixmap)
