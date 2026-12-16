"""Windows 11 Fluent-inspired QSS themes (Dark Mica & Light Mica)."""

from __future__ import annotations


DARK_THEME = """
QWidget#PopupCard {
    background-color: #1C1E26;
    border: 1px solid #35394A;
    border-radius: 14px;
    color: #F0F2F5;
    font-family: "Segoe UI Variable", "Microsoft YaHei UI", "Noto Sans CJK SC", "Ubuntu", sans-serif;
    font-size: 13px;
}
QWidget#HeaderBar {
    background-color: #242733;
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
    border-bottom: 1px solid #323646;
}
QLabel#ModeBadge {
    background-color: #3B82F6;
    color: #FFFFFF;
    border-radius: 6px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: bold;
}
QComboBox {
    background-color: #2C3040;
    color: #F0F2F5;
    border: 1px solid #3E4357;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 12px;
}
QComboBox:hover {
    border-color: #60A5FA;
    background-color: #32374A;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #242733;
    color: #F0F2F5;
    selection-background-color: #3B82F6;
    selection-color: #FFFFFF;
    border: 1px solid #3E4357;
    border-radius: 6px;
    padding: 2px;
}
QPushButton#IconBtn {
    background-color: transparent;
    color: #A1A7BC;
    border: none;
    border-radius: 7px;
    padding: 4px 7px;
    font-size: 13px;
}
QPushButton#IconBtn:hover {
    background-color: #333748;
    color: #FFFFFF;
}
QPushButton#IconBtn[pinned="true"] {
    background-color: #3B82F6;
    color: #FFFFFF;
}
QPushButton#IconBtn[starred="true"] {
    color: #FBBF24;
}
QPlainTextEdit#SourceEdit {
    background-color: #232632;
    color: #E5E7EB;
    border: 1px solid #343849;
    border-radius: 9px;
    padding: 7px 10px;
    font-size: 13px;
    selection-background-color: #3B82F6;
}
QPlainTextEdit#SourceEdit:focus {
    border: 1px solid #60A5FA;
    background-color: #262A37;
}
QTextBrowser#ResultView {
    background-color: #212430;
    color: #F3F4F6;
    border: 1px solid #303444;
    border-radius: 9px;
    padding: 10px 12px;
    font-size: 14px;
    selection-background-color: #3B82F6;
}
QPushButton#PrimaryBtn {
    background-color: #3B82F6;
    color: #FFFFFF;
    border: none;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton#PrimaryBtn:hover {
    background-color: #2563EB;
}
QPushButton#SecondaryBtn {
    background-color: #2C3040;
    color: #E2E6F0;
    border: 1px solid #3E4357;
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 12px;
}
QPushButton#SecondaryBtn:hover {
    background-color: #373C50;
    border-color: #525870;
}
QLabel#StatusLabel {
    color: #8E95A8;
    font-size: 11px;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: #42475C;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #5A617D;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

LIGHT_THEME = """
QWidget#PopupCard {
    background-color: #FAFAFC;
    border: 1px solid #D5DAE6;
    border-radius: 14px;
    color: #1A1D24;
    font-family: "Segoe UI Variable", "Microsoft YaHei UI", "Noto Sans CJK SC", "Ubuntu", sans-serif;
    font-size: 13px;
}
QWidget#HeaderBar {
    background-color: #F1F3F8;
    border-top-left-radius: 13px;
    border-top-right-radius: 13px;
    border-bottom: 1px solid #E2E6F0;
}
QLabel#ModeBadge {
    background-color: #2563EB;
    color: #FFFFFF;
    border-radius: 6px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: bold;
}
QComboBox {
    background-color: #FFFFFF;
    color: #1F2937;
    border: 1px solid #CFD6E3;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 12px;
}
QComboBox:hover {
    border-color: #3B82F6;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #1F2937;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
    border: 1px solid #CFD6E3;
    border-radius: 6px;
}
QPushButton#IconBtn {
    background-color: transparent;
    color: #64748B;
    border: none;
    border-radius: 7px;
    padding: 4px 7px;
    font-size: 13px;
}
QPushButton#IconBtn:hover {
    background-color: #E2E8F0;
    color: #0F172A;
}
QPushButton#IconBtn[pinned="true"] {
    background-color: #2563EB;
    color: #FFFFFF;
}
QPushButton#IconBtn[starred="true"] {
    color: #D97706;
}
QPlainTextEdit#SourceEdit {
    background-color: #FFFFFF;
    color: #1F2937;
    border: 1px solid #D8DEE9;
    border-radius: 9px;
    padding: 7px 10px;
    font-size: 13px;
}
QPlainTextEdit#SourceEdit:focus {
    border: 1px solid #3B82F6;
}
QTextBrowser#ResultView {
    background-color: #FFFFFF;
    color: #111827;
    border: 1px solid #E2E6F0;
    border-radius: 9px;
    padding: 10px 12px;
    font-size: 14px;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#SecondaryBtn {
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #CFD6E3;
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 12px;
}
QPushButton#SecondaryBtn:hover {
    background-color: #F1F5F9;
}
QLabel#StatusLabel {
    color: #64748B;
    font-size: 11px;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


def get_theme_qss(theme: str) -> str:
    return LIGHT_THEME if theme == "light" else DARK_THEME
