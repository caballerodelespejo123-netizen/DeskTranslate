#!/usr/bin/env python3
"""CLI helper to trigger translation of currently selected text or clipboard.

Bind this script to a desktop global keyboard shortcut (e.g. Ctrl+Alt+T) so
you can highlight text in any application (PDF, IDE, terminal, notes) and
immediately pop up DeskTranslate.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

from desk_translate.config import AppConfig


def _read_selection_cli() -> str:
    for cmd in (
        ["wl-paste", "--primary", "--no-newline"],
        ["xclip", "-o", "-selection", "primary"],
        ["wl-paste", "--no-newline"],
        ["xclip", "-o", "-selection", "clipboard"],
    ):
        if shutil.which(cmd[0]):
            try:
                out = subprocess.check_output(cmd, timeout=0.6, stderr=subprocess.DEVNULL)
                text = out.decode("utf-8", errors="ignore").strip()
                if text:
                    return text
            except Exception:
                continue
    return ""


def main() -> int:
    cfg = AppConfig.load()
    base_url = f"http://{cfg.http_host}:{cfg.http_port}"

    text = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else _read_selection_cli()
    if text:
        url = f"{base_url}/translate"
        payload = json.dumps({"text": text}).encode("utf-8")
    else:
        url = f"{base_url}/translate_selection"
        payload = b"{}"

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            return 0 if resp.status == 200 else 1
    except urllib.error.URLError as exc:
        print(f"无法连接 DeskTranslate ({base_url})，请先启动 main.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
