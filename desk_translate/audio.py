"""Asynchronous audio pronunciation player with multi-source TTS and PipeWire/Pulse playback."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable

import requests


_CACHE_DIR = Path(tempfile.gettempdir()) / "desk_translate_audio"
_YOUDAO_TTS_URL = "https://dict.youdao.com/dictvoice"
_BAIDU_TTS_URL = "https://fanyi.baidu.com/gettts"
_GOOGLE_TTS_URL = "https://translate.google.com/translate_tts"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}

_YOUDAO_LANG_MAP = {
    "en": "en",
    "ja": "jap",
    "ko": "ko",
    "fr": "fr",
    "de": "de",
    "es": "es",
    "ru": "ru",
    "ar": "ar",
    "zh-CN": "zh",
    "zh-TW": "zh",
    "zh": "zh",
    "lzh": "zh",
}

_BAIDU_LANG_MAP = {
    "en": "en",
    "zh-CN": "zh",
    "zh-TW": "zh",
    "zh": "zh",
    "lzh": "zh",
    "ja": "jp",
    "ko": "kor",
    "de": "de",
    "fr": "fra",
    "es": "spa",
    "ru": "ru",
    "ar": "ara",
    "el": "el",
}

_SPD_LANG_MAP = {
    "en": "en",
    "de": "de",
    "ko": "ko",
    "ja": "ja",
    "el": "el",
    "la": "la",
    "fr": "fr",
    "es": "es",
    "ru": "ru",
    "zh-CN": "zh",
    "zh-TW": "zh",
    "lzh": "zh",
}


class AudioPlayer:
    """Downloads, decodes, caches, and plays pronunciation audio in a background thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    def stop(self) -> None:
        with self._lock:
            if self._proc and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            self._proc = None
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.winmm.mciSendStringW("close desktrans_audio", None, 0, None)
            except Exception:
                pass

    def play_async(
        self,
        source: str,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        """Play a direct audio URL or a 'tts:<lang>:<text>' virtual URI."""
        self.stop()
        thread = threading.Thread(
            target=self._play_worker,
            args=(source, on_status),
            daemon=True,
        )
        thread.start()

    def _log(self, msg: str) -> None:
        if sys.stderr is not None:
            try:
                print(f"[DeskTranslate Audio] {msg}", file=sys.stderr, flush=True)
            except Exception:
                pass

    def _play_worker(
        self,
        source: str,
        on_status: Callable[[str], None] | None,
    ) -> None:
        try:
            if on_status:
                on_status("🔊 正在获取音频...")

            if source.startswith("tts:"):
                parts = source.split(":", 2)
                if len(parts) != 3:
                    if on_status:
                        on_status("发音参数无效")
                    return
                _, lang, text = parts
                audio_path, src_name = self._fetch_tts_audio(lang, text)
                if audio_path:
                    ok = self._play_file(audio_path, src_name, on_status)
                    if ok:
                        return
                # Fallback to local speech-dispatcher if installed
                if self._speak_offline(lang, text, on_status):
                    return
                if on_status:
                    on_status("⚠ 发音失败（请查看终端日志）")
                return

            audio_path = self._download_direct(source)
            if audio_path and self._play_file(audio_path, "在线词典音频", on_status):
                return
            if on_status:
                on_status("⚠ 在线音频无法播放，请点「语音朗读」重试")
        except Exception as exc:
            self._log(f"Unexpected error: {exc}")
            if on_status:
                on_status(f"⚠ 发音异常: {exc}")

    def _is_valid_audio_response(self, resp: requests.Response) -> bool:
        if resp.status_code != 200 or len(resp.content) < 512:
            return False
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype or "application/json" in ctype or "text/plain" in ctype:
            return False
        return True

    def _fetch_tts_audio(self, lang: str, text: str) -> tuple[Path | None, str]:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        clipped = text.strip()[:200]
        digest = hashlib.sha256(f"{lang}:{clipped}".encode("utf-8")).hexdigest()[:24]
        target = _CACHE_DIR / f"tts_{digest}.mp3"
        if target.exists() and target.stat().st_size >= 512:
            return target, "缓存语音"

        # 1. Youdao Dict Voice (fast & reliable in China)
        yd_lang = _YOUDAO_LANG_MAP.get(lang)
        if yd_lang:
            try:
                params = {"audio": clipped, "type": "2"}
                if yd_lang != "en":
                    params["le"] = yd_lang
                resp = requests.get(_YOUDAO_TTS_URL, params=params, headers=_HEADERS, timeout=5)
                if self._is_valid_audio_response(resp):
                    target.write_bytes(resp.content)
                    return target, "有道语音"
                self._log(f"Youdao TTS rejected: status={resp.status_code} len={len(resp.content)}")
            except Exception as exc:
                self._log(f"Youdao TTS error: {exc}")

        # 2. Baidu Fanyi TTS (fast & reliable in China, supports el/de/ko/ja/etc.)
        bd_lang = _BAIDU_LANG_MAP.get(lang)
        if bd_lang:
            try:
                resp = requests.get(
                    _BAIDU_TTS_URL,
                    params={"lan": bd_lang, "text": clipped, "spd": "3", "source": "web"},
                    headers=_HEADERS,
                    timeout=5,
                )
                if self._is_valid_audio_response(resp):
                    target.write_bytes(resp.content)
                    return target, "百度语音"
                self._log(f"Baidu TTS rejected: status={resp.status_code} len={len(resp.content)}")
            except Exception as exc:
                self._log(f"Baidu TTS error: {exc}")

        # 3. Google Translate TTS (supports Latin, Greek, etc.)
        try:
            resp = requests.get(
                _GOOGLE_TTS_URL,
                params={"ie": "UTF-8", "client": "tw-ob", "tl": lang, "q": clipped},
                headers=_HEADERS,
                timeout=5,
            )
            if self._is_valid_audio_response(resp):
                target.write_bytes(resp.content)
                return target, "Google语音"
            self._log(f"Google TTS rejected: status={resp.status_code} len={len(resp.content)}")
        except Exception as exc:
            self._log(f"Google TTS error: {exc}")

        return None, ""

    def _download_direct(self, url: str) -> Path | None:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        ext = ".ogg" if ".ogg" in url.lower() else ".mp3"
        target = _CACHE_DIR / f"net_{digest}{ext}"
        if target.exists() and target.stat().st_size >= 512:
            return target
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=8, allow_redirects=True)
            if self._is_valid_audio_response(resp):
                target.write_bytes(resp.content)
                return target
            self._log(f"Direct audio rejected ({url}): status={resp.status_code} len={len(resp.content)}")
        except Exception as exc:
            self._log(f"Direct audio download error ({url}): {exc}")
        return None

    def _decode_to_wav(self, src: Path) -> Path | None:
        """Decode any audio format (mp3/ogg/opus) to PCM WAV via ffmpeg."""
        if src.suffix.lower() == ".wav":
            return src
        if not shutil.which("ffmpeg"):
            return None
        wav_path = src.with_suffix(".wav")
        if wav_path.exists() and wav_path.stat().st_size >= 1024:
            return wav_path
        try:
            res = subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "2", "-ar", "44100", str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=8,
            )
            if res.returncode == 0 and wav_path.exists() and wav_path.stat().st_size >= 1024:
                return wav_path
            self._log(f"ffmpeg decode failed: {res.stderr.decode('utf-8', errors='ignore').strip()}")
        except Exception as exc:
            self._log(f"ffmpeg decode exception: {exc}")
        return None

    def _play_file(
        self,
        path: Path,
        src_name: str,
        on_status: Callable[[str], None] | None,
    ) -> bool:
        # Windows 11 native zero-dependency playback via winmm MCI (supports MP3 & WAV)
        if sys.platform == "win32" and path.suffix.lower() in (".mp3", ".wav"):
            if self._play_windows_mci(path, src_name, on_status):
                return True

        cmds: list[tuple[str, list[str]]] = []

        # 1. Most reliable on Ubuntu PipeWire/PulseAudio: ffmpeg -> WAV -> paplay
        if shutil.which("paplay"):
            wav_path = self._decode_to_wav(path)
            if wav_path:
                cmds.append(("paplay", ["paplay", str(wav_path)]))

        # 2. Fallback: ffplay
        if shutil.which("ffplay"):
            cmds.append(("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error", str(path)]))

        # 3. Fallback: mpv
        if shutil.which("mpv"):
            cmds.append(("mpv", ["mpv", "--no-video", "--really-quiet", str(path)]))

        # 4. Fallback: GStreamer non-interactive
        if shutil.which("gst-play-1.0"):
            cmds.append(("gst-play", ["gst-play-1.0", "--no-interactive", "--quiet", str(path)]))

        if not cmds:
            self._log("No audio player binary found.")
            return False

        for player_name, cmd in cmds:
            if on_status:
                on_status(f"🔊 正在播放 ({src_name})...")
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                with self._lock:
                    self._proc = proc
                _, err_bytes = proc.communicate()
                if proc.returncode == 0:
                    if on_status:
                        on_status("就绪")
                    return True
                err_txt = err_bytes.decode("utf-8", errors="ignore").strip()
                self._log(f"{player_name} exited with {proc.returncode}: {err_txt}")
            except Exception as exc:
                self._log(f"{player_name} exception: {exc}")
                continue
        return False

    def _play_windows_mci(
        self,
        path: Path,
        src_name: str,
        on_status: Callable[[str], None] | None,
    ) -> bool:
        try:
            import ctypes

            mci = ctypes.windll.winmm.mciSendStringW
            alias = "desktrans_audio"
            mci(f"close {alias}", None, 0, None)
            if on_status:
                on_status(f"🔊 正在播放 ({src_name})...")
            rc = mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, None)
            if rc != 0:
                rc = mci(f'open "{path}" alias {alias}', None, 0, None)
            if rc != 0:
                self._log(f"Windows MCI open failed: code={rc}")
                return False
            rc = mci(f"play {alias} wait", None, 0, None)
            mci(f"close {alias}", None, 0, None)
            if rc == 0:
                if on_status:
                    on_status("就绪")
                return True
            self._log(f"Windows MCI play failed: code={rc}")
            return False
        except Exception as exc:
            self._log(f"Windows MCI exception: {exc}")
            return False

    def _speak_offline(
        self,
        lang: str,
        text: str,
        on_status: Callable[[str], None] | None,
    ) -> bool:
        if sys.platform == "win32":
            return self._speak_windows_sapi(text, on_status)

        spd_lang = _SPD_LANG_MAP.get(lang, "en")
        cmd: list[str] | None = None
        if shutil.which("espeak-ng"):
            cmd = ["espeak-ng", "-v", spd_lang, text[:200]]
        elif shutil.which("espeak"):
            cmd = ["espeak", "-v", spd_lang, text[:200]]
        elif shutil.which("spd-say"):
            cmd = ["spd-say", "-w", "-l", spd_lang, text[:200]]
        if not cmd:
            return False

        try:
            if on_status:
                on_status("🔊 本地语音朗读中...")
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            with self._lock:
                self._proc = proc
            _, err_bytes = proc.communicate()
            if proc.returncode == 0:
                if on_status:
                    on_status("就绪")
                return True
            self._log(f"Offline TTS failed: {err_bytes.decode('utf-8', errors='ignore').strip()}")
        except Exception as exc:
            self._log(f"Offline TTS exception: {exc}")
        return False

    def _speak_windows_sapi(
        self,
        text: str,
        on_status: Callable[[str], None] | None,
    ) -> bool:
        """Speak text offline on Windows 11 using built-in System.Speech SAPI."""
        safe = text[:200].replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Speak('{safe}')"
        )
        try:
            if on_status:
                on_status("🔊 Windows 语音朗读中...")
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
            )
            with self._lock:
                self._proc = proc
            proc.wait()
            if proc.returncode == 0:
                if on_status:
                    on_status("就绪")
                return True
        except Exception as exc:
            self._log(f"Windows SAPI exception: {exc}")
        return False
