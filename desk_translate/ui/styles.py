"""Clean macOS / Frost Minimalist QSS themes inspired by LexiTranslate & SwiftTrans."""

from __future__ import annotations


LIGHT_THEME = """
QWidget#PopupCard {
    background-color: #F4F6FA;
    border: 1px solid #DCE2EC;
    border-radius: 16px;
    color: #111827;
    font-family: "Inter", "Segoe UI Variable", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", "Ubuntu", sans-serif;
    font-size: 13px;
}
QWidget#HeaderBar {
    background-color: #FFFFFF;
    border-top-left-radius: 15px;
    border-top-right-radius: 15px;
    border-bottom: 1px solid #E5E9F2;
}
QLabel#BrandIcon {
    background-color: #2563EB;
    color: #FFFFFF;
    border-radius: 7px;
    font-size: 12px;
    font-weight: bold;
}
QLabel#BrandTitle {
    color: #111827;
    font-size: 14px;
    font-weight: 700;
}
QLabel#ModeBadge {
    background-color: #EFF6FF;
    color: #2563EB;
    border: 1px solid #DBEAFE;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#DotClose {
    background-color: #FF5F56;
    border: 1px solid #E0443E;
    border-radius: 6px;
}
QPushButton#DotClose:hover { background-color: #FF3B30; }
QPushButton#DotPin {
    background-color: #FFBD2E;
    border: 1px solid #DEA123;
    border-radius: 6px;
}
QPushButton#DotPin[pinned="true"] {
    background-color: #2563EB;
    border: 1px solid #1D4ED8;
}
QPushButton#DotExpand {
    background-color: #27C93F;
    border: 1px solid #1AAB29;
    border-radius: 6px;
}
QLineEdit#QuickSearch {
    background-color: #F8FAFC;
    color: #1F2937;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 12px;
}
QLineEdit#QuickSearch:focus {
    background-color: #FFFFFF;
    border: 1px solid #3B82F6;
}
QWidget#ThemeSwitchBox {
    background-color: #F1F5F9;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}
QPushButton#ThemeBtn {
    background-color: transparent;
    color: #64748B;
    border: none;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 12px;
}
QPushButton#ThemeBtn[active="true"] {
    background-color: #FFFFFF;
    color: #2563EB;
    font-weight: bold;
}
QWidget#Sidebar {
    background-color: #FFFFFF;
    border-right: 1px solid #E5E9F2;
    border-bottom-left-radius: 15px;
}
QPushButton#NavBtn {
    background-color: transparent;
    color: #475569;
    border: none;
    border-radius: 9px;
    padding: 8px 11px;
    font-size: 12.5px;
    font-weight: 500;
    text-align: left;
}
QPushButton#NavBtn:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}
QPushButton#NavBtn[active="true"] {
    background-color: #EFF6FF;
    color: #2563EB;
    font-weight: 600;
}
QLabel#SidebarStat {
    color: #64748B;
    background-color: #F8FAFC;
    border: 1px solid #E5E9F2;
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 11px;
}
QComboBox {
    background-color: #FFFFFF;
    color: #111827;
    border: 1px solid #DCE2EC;
    border-radius: 9px;
    padding: 5px 11px;
    font-size: 12.5px;
    font-weight: 500;
}
QComboBox:hover {
    border-color: #93C5FD;
    background-color: #FDFEFF;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #111827;
    selection-background-color: #EFF6FF;
    selection-color: #2563EB;
    border: 1px solid #DCE2EC;
    border-radius: 8px;
    padding: 3px;
}
QPushButton#SwapBtn {
    background-color: #FFFFFF;
    color: #475569;
    border: 1px solid #DCE2EC;
    border-radius: 9px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#SwapBtn:hover {
    background-color: #EFF6FF;
    color: #2563EB;
    border-color: #93C5FD;
}
QWidget#PaneCard, QWidget#DictCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 13px;
}
QPlainTextEdit#SourceEdit {
    background-color: transparent;
    color: #111827;
    border: none;
    padding: 4px 2px;
    font-size: 14px;
    selection-background-color: #BFDBFE;
    selection-color: #111827;
}
QTextBrowser#ResultView, QTextBrowser#DictView {
    background-color: transparent;
    color: #111827;
    border: none;
    padding: 2px;
    font-size: 14px;
    selection-background-color: #BFDBFE;
    selection-color: #111827;
}
QLabel#DictHeader {
    color: #1E293B;
    font-size: 12px;
    font-weight: 700;
}
QLabel#CharCount {
    color: #94A3B8;
    font-size: 11.5px;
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
    background-color: #F1F5F9;
    color: #1E293B;
}
QPushButton#IconBtn[pinned="true"] {
    background-color: #EFF6FF;
    color: #2563EB;
}
QPushButton#IconBtn[starred="true"] {
    color: #F59E0B;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#SecondaryBtn {
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #DCE2EC;
    border-radius: 8px;
    padding: 5px 11px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #F8FAFC;
    border-color: #CBD5E1;
}
QWidget#FooterBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E5E9F2;
    border-bottom-right-radius: 15px;
}
QLabel#StatusLabel {
    color: #64748B;
    font-size: 11.5px;
}
QLabel#ShortcutHint {
    color: #94A3B8;
    font-size: 11.5px;
}
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    color: #111827;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    gridline-color: #EEF2F7;
    selection-background-color: #EFF6FF;
    selection-color: #1E3A8A;
    font-size: 12.5px;
}
QHeaderView::section {
    background-color: #F8FAFC;
    color: #475569;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    padding: 6px 6px;
    font-size: 11.5px;
    font-weight: 600;
}
QTabBar::tab {
    background-color: transparent;
    color: #64748B;
    padding: 6px 12px;
    margin-right: 4px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background-color: #EFF6FF;
    color: #2563EB;
    font-weight: 600;
}
QTabBar::tab:hover:!selected {
    background-color: #F1F5F9;
}
QLineEdit {
    background-color: #FFFFFF;
    color: #111827;
    border: 1px solid #DCE2EC;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12.5px;
}
QLineEdit:focus {
    border-color: #3B82F6;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: #94A3B8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollArea#LangChipScroll {
    background: transparent;
    border: none;
}
QWidget#LangChipContainer {
    background: transparent;
}
QPushButton#LangChip {
    background-color: #FFFFFF;
    color: #475569;
    border: 1px solid #DCE2EC;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 500;
}
QPushButton#LangChip:hover {
    background-color: #F1F5F9;
    border-color: #93C5FD;
    color: #1E293B;
}
QPushButton#LangChip[active="true"] {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #2563EB;
    font-weight: 600;
}
QScrollBar:horizontal {
    background: transparent;
    height: 4px;
    margin: 0 2px;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 2px;
    min-width: 20px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
"""

DARK_THEME = """
QWidget#PopupCard {
    background-color: #141720;
    border: 1px solid #262C3D;
    border-radius: 16px;
    color: #F1F5F9;
    font-family: "Inter", "Segoe UI Variable", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", "Ubuntu", sans-serif;
    font-size: 13px;
}
QWidget#HeaderBar {
    background-color: #1A1E2A;
    border-top-left-radius: 15px;
    border-top-right-radius: 15px;
    border-bottom: 1px solid #262C3D;
}
QLabel#BrandIcon {
    background-color: #3B82F6;
    color: #FFFFFF;
    border-radius: 7px;
    font-size: 12px;
    font-weight: bold;
}
QLabel#BrandTitle {
    color: #F8FAFC;
    font-size: 14px;
    font-weight: 700;
}
QLabel#ModeBadge {
    background-color: #1E2D4A;
    color: #60A5FA;
    border: 1px solid #2A3F66;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#DotClose {
    background-color: #FF5F56;
    border: 1px solid #E0443E;
    border-radius: 6px;
}
QPushButton#DotPin {
    background-color: #FFBD2E;
    border: 1px solid #DEA123;
    border-radius: 6px;
}
QPushButton#DotPin[pinned="true"] {
    background-color: #3B82F6;
    border: 1px solid #60A5FA;
}
QPushButton#DotExpand {
    background-color: #27C93F;
    border: 1px solid #1AAB29;
    border-radius: 6px;
}
QLineEdit#QuickSearch {
    background-color: #222736;
    color: #E2E8F0;
    border: 1px solid #30374D;
    border-radius: 8px;
    padding: 4px 10px;
    font-size: 12px;
}
QLineEdit#QuickSearch:focus {
    background-color: #262C3E;
    border: 1px solid #60A5FA;
}
QWidget#ThemeSwitchBox {
    background-color: #222736;
    border: 1px solid #30374D;
    border-radius: 8px;
}
QPushButton#ThemeBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 12px;
}
QPushButton#ThemeBtn[active="true"] {
    background-color: #31384D;
    color: #60A5FA;
    font-weight: bold;
}
QWidget#Sidebar {
    background-color: #181C27;
    border-right: 1px solid #262C3D;
    border-bottom-left-radius: 15px;
}
QPushButton#NavBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 9px;
    padding: 8px 11px;
    font-size: 12.5px;
    font-weight: 500;
    text-align: left;
}
QPushButton#NavBtn:hover {
    background-color: #232838;
    color: #F1F5F9;
}
QPushButton#NavBtn[active="true"] {
    background-color: #1E2D4A;
    color: #60A5FA;
    font-weight: 600;
}
QLabel#SidebarStat {
    color: #94A3B8;
    background-color: #1F2433;
    border: 1px solid #2D3448;
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 11px;
}
QComboBox {
    background-color: #1E2330;
    color: #F1F5F9;
    border: 1px solid #30374D;
    border-radius: 9px;
    padding: 5px 11px;
    font-size: 12.5px;
    font-weight: 500;
}
QComboBox:hover {
    border-color: #60A5FA;
    background-color: #23293A;
}
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background-color: #1E2330;
    color: #F1F5F9;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
    border: 1px solid #30374D;
    border-radius: 8px;
    padding: 3px;
}
QPushButton#SwapBtn {
    background-color: #1E2330;
    color: #CBD5E1;
    border: 1px solid #30374D;
    border-radius: 9px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#SwapBtn:hover {
    background-color: #1E2D4A;
    color: #60A5FA;
    border-color: #60A5FA;
}
QWidget#PaneCard, QWidget#DictCard {
    background-color: #1B202C;
    border: 1px solid #2B3245;
    border-radius: 13px;
}
QPlainTextEdit#SourceEdit {
    background-color: transparent;
    color: #F1F5F9;
    border: none;
    padding: 4px 2px;
    font-size: 14px;
    selection-background-color: #2563EB;
}
QTextBrowser#ResultView, QTextBrowser#DictView {
    background-color: transparent;
    color: #F1F5F9;
    border: none;
    padding: 2px;
    font-size: 14px;
    selection-background-color: #2563EB;
}
QLabel#DictHeader {
    color: #CBD5E1;
    font-size: 12px;
    font-weight: 700;
}
QLabel#CharCount {
    color: #64748B;
    font-size: 11.5px;
}
QPushButton#IconBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 7px;
    padding: 4px 7px;
    font-size: 13px;
}
QPushButton#IconBtn:hover {
    background-color: #282F42;
    color: #FFFFFF;
}
QPushButton#IconBtn[pinned="true"] {
    background-color: #1E2D4A;
    color: #60A5FA;
}
QPushButton#IconBtn[starred="true"] { color: #FBBF24; }
QPushButton#PrimaryBtn {
    background-color: #3B82F6;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover { background-color: #2563EB; }
QPushButton#SecondaryBtn {
    background-color: #232838;
    color: #E2E8F0;
    border: 1px solid #343C54;
    border-radius: 8px;
    padding: 5px 11px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #2C3347;
    border-color: #475569;
}
QWidget#FooterBar {
    background-color: #1A1E2A;
    border-top: 1px solid #262C3D;
    border-bottom-right-radius: 15px;
}
QLabel#StatusLabel { color: #94A3B8; font-size: 11.5px; }
QLabel#ShortcutHint { color: #64748B; font-size: 11.5px; }
QTableWidget {
    background-color: #1B202C;
    alternate-background-color: #202635;
    color: #F1F5F9;
    border: 1px solid #2B3245;
    border-radius: 10px;
    gridline-color: #262C3D;
    selection-background-color: #1E2D4A;
    selection-color: #93C5FD;
    font-size: 12.5px;
}
QHeaderView::section {
    background-color: #202635;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #2B3245;
    padding: 6px 6px;
    font-size: 11.5px;
    font-weight: 600;
}
QTabBar::tab {
    background-color: transparent;
    color: #94A3B8;
    padding: 6px 12px;
    margin-right: 4px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background-color: #1E2D4A;
    color: #60A5FA;
    font-weight: 600;
}
QTabBar::tab:hover:!selected { background-color: #232838; }
QLineEdit {
    background-color: #1E2330;
    color: #F1F5F9;
    border: 1px solid #30374D;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 12.5px;
}
QLineEdit:focus { border-color: #60A5FA; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 2px 0; }
QScrollBar::handle:vertical { background: #3B445E; border-radius: 3px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #525E82; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollArea#LangChipScroll {
    background: transparent;
    border: none;
}
QWidget#LangChipContainer {
    background: transparent;
}
QPushButton#LangChip {
    background-color: #1E2330;
    color: #94A3B8;
    border: 1px solid #30374D;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 500;
}
QPushButton#LangChip:hover {
    background-color: #282F42;
    border-color: #60A5FA;
    color: #F1F5F9;
}
QPushButton#LangChip[active="true"] {
    background-color: #3B82F6;
    color: #FFFFFF;
    border: 1px solid #60A5FA;
    font-weight: 600;
}
QScrollBar:horizontal {
    background: transparent;
    height: 4px;
    margin: 0 2px;
}
QScrollBar::handle:horizontal {
    background: #3B445E;
    border-radius: 2px;
    min-width: 20px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
"""

_NATIVE_WINDOW_OVERRIDE = """
QWidget#PopupCard, QWidget#HeaderBar, QWidget#Sidebar, QWidget#FooterBar {
    border-radius: 0px;
}
"""


def get_theme_qss(theme: str, native_window: bool = False) -> str:
    base = DARK_THEME if theme == "dark" else LIGHT_THEME
    return base + (_NATIVE_WINDOW_OVERRIDE if native_window else "")
