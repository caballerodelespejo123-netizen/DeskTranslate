"""Translation engines package."""

from .base import BaseTranslator, TranslationResult, WordEntry, is_single_word
from .manager import TranslationManager

__all__ = [
    "BaseTranslator",
    "TranslationManager",
    "TranslationResult",
    "WordEntry",
    "is_single_word",
]
