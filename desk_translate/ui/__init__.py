"""UI components package."""

from .history_dialog import HistoryDialog
from .icon import create_app_icon
from .popup import TranslatePopup
from .quick_pill import QuickTranslatePill
from .settings_dialog import SettingsDialog

__all__ = [
    "HistoryDialog",
    "QuickTranslatePill",
    "TranslatePopup",
    "SettingsDialog",
    "create_app_icon",
]
