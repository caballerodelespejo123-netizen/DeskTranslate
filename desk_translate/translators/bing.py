"""Microsoft Bing / Edge free translation provider."""

from __future__ import annotations

import threading
import time

import requests

from .base import BaseTranslator, TranslationResult, is_single_word


_LANG_MAP = {
    "zh-CN": "zh-Hans",
    "zh-TW": "zh-Hant",
}


class BingTranslator(BaseTranslator):
    provider_id = "bing"
    provider_name = "Bing 微软翻译"
    description = "微软 Edge 免费翻译接口，免 API Key，国内网络友好"

    AUTH_URL = "https://edge.microsoft.com/translate/auth"
    TRANSLATE_URL = "https://api-edge.cognitive.microsofttranslator.com/translate"

    def __init__(self) -> None:
        self._token: str = ""
        self._token_expire_at: float = 0.0
        self._lock = threading.Lock()

    def _get_token(self, timeout: int) -> str:
        now = time.time()
        with self._lock:
            if self._token and now < self._token_expire_at:
                return self._token
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0"
                )
            }
            resp = requests.get(self.AUTH_URL, headers=headers, timeout=timeout)
            resp.raise_for_status()
            self._token = resp.text.strip()
            # Edge JWT typically lasts 10 minutes; refresh after 8 minutes.
            self._token_expire_at = now + 480
            return self._token

    def translate(
        self,
        text: str,
        source_lang: str = "auto",
        target_lang: str = "zh-CN",
        timeout: int = 8,
    ) -> TranslationResult:
        token = self._get_token(timeout)
        mapped_target = _LANG_MAP.get(target_lang, target_lang)
        params: dict[str, str] = {
            "api-version": "3.0",
            "to": mapped_target,
        }
        if source_lang and source_lang != "auto":
            params["from"] = _LANG_MAP.get(source_lang, source_lang)

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        resp = requests.post(
            self.TRANSLATE_URL,
            params=params,
            headers=headers,
            json=[{"Text": text}],
            timeout=timeout,
        )
        if resp.status_code == 401:
            # Token expired early; clear and retry once.
            with self._lock:
                self._token = ""
                self._token_expire_at = 0.0
            token = self._get_token(timeout)
            headers["Authorization"] = f"Bearer {token}"
            resp = requests.post(
                self.TRANSLATE_URL,
                params=params,
                headers=headers,
                json=[{"Text": text}],
                timeout=timeout,
            )

        resp.raise_for_status()
        payload = resp.json()
        first = payload[0]
        detected = (first.get("detectedLanguage") or {}).get("language", source_lang)
        translations = first.get("translations") or []
        translated_text = translations[0].get("text", "") if translations else ""

        return TranslationResult(
            source_text=text,
            translated_text=translated_text.strip(),
            provider_id=self.provider_id,
            provider_name=self.provider_name,
            detected_lang=detected,
            target_lang=target_lang,
            is_word=is_single_word(text),
        )
