"""Local HTTP bridge server for browser extension and hotkey triggers."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from PyQt5.QtCore import QObject, pyqtSignal


class BridgeSignals(QObject):
    """Qt signals emitted safely from the HTTP server thread."""

    translate_text = pyqtSignal(str, str)  # (text, optional_provider)
    translate_selection = pyqtSignal()
    show_window = pyqtSignal()


class LocalBridgeServer:
    """HTTP server on 127.0.0.1 accepting translation requests."""

    def __init__(
        self,
        host: str,
        port: int,
        signals: BridgeSignals,
        status_provider: Callable[[], dict],
    ) -> None:
        self._host = host
        self._port = port
        self._signals = signals
        self._status_provider = status_provider
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        signals = self._signals
        status_provider = self._status_provider

        class Handler(BaseHTTPRequestHandler):
            def _send_cors_headers(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

            def _send_json(self, status_code: int, payload: dict) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status_code)
                self._send_cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self._send_cors_headers()
                self.end_headers()

            def do_GET(self) -> None:
                if self.path == "/health":
                    self._send_json(200, status_provider())
                else:
                    self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                if self.path == "/translate":
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(min(length, 65536))
                    try:
                        data = json.loads(raw.decode("utf-8") or "{}")
                    except Exception:
                        self._send_json(400, {"error": "invalid_json"})
                        return
                    text = str(data.get("text") or "").strip()
                    provider = str(data.get("provider") or "").strip()
                    if not text:
                        self._send_json(400, {"error": "empty_text"})
                        return
                    signals.translate_text.emit(text, provider)
                    self._send_json(200, {"ok": True})
                elif self.path == "/translate_selection":
                    signals.translate_selection.emit()
                    self._send_json(200, {"ok": True})
                elif self.path == "/show":
                    signals.show_window.emit()
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "not_found"})

            def log_message(self, format: str, *args) -> None:  # noqa: A002
                # Silence default stderr HTTP access logs.
                return

        self._httpd = ThreadingHTTPServer((self._host, self._port), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
