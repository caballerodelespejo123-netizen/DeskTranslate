#!/usr/bin/env bash
# Register a GNOME custom keyboard shortcut (Ctrl+Alt+T) to trigger DeskTranslate.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMMAND="python3 \"${PROJECT_DIR}/trigger_translate.py\""
BINDING="${1:-<Control><Alt>t}"
SLOT_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/desk-translate/"

CURRENT="$(gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings)"
if [[ "$CURRENT" != *"$SLOT_PATH"* ]]; then
  if [[ "$CURRENT" == "@as []" || "$CURRENT" == "[]" ]]; then
    NEW_LIST="['${SLOT_PATH}']"
  else
    NEW_LIST="${CURRENT%]*}, '${SLOT_PATH}']"
  fi
  gsettings set org.gnome.settings-daemon.plugins.media-keys custom-keybindings "$NEW_LIST"
fi

SCHEMA="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${SLOT_PATH}"
gsettings set "$SCHEMA" name "DeskTranslate 翻译选中文本"
gsettings set "$SCHEMA" command "$COMMAND"
gsettings set "$SCHEMA" binding "$BINDING"

echo "已注册 GNOME 全局快捷键: ${BINDING} -> ${COMMAND}"
