#!/usr/bin/env bash
# Build native Debian/Ubuntu .deb package and portable Linux .tar.gz for DeskTranslate
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(python3 -c 'import desk_translate; print(desk_translate.__version__)' 2>/dev/null || echo 1.4.0)"
DIST_DIR="$ROOT_DIR/dist"
PKG_NAME="desktranslate"
STAGE_DIR="$ROOT_DIR/build/linux_deb"
DEB_OUT="$DIST_DIR/${PKG_NAME}_${VERSION}_all.deb"
TAR_OUT="$DIST_DIR/DeskTranslate-Linux-${VERSION}.tar.gz"

mkdir -p "$DIST_DIR"
rm -rf "$STAGE_DIR"
mkdir -p \
  "$STAGE_DIR/DEBIAN" \
  "$STAGE_DIR/opt/desktranslate" \
  "$STAGE_DIR/usr/bin" \
  "$STAGE_DIR/usr/share/applications" \
  "$STAGE_DIR/usr/share/icons/hicolor/256x256/apps"

# Copy application source (exclude __pycache__ / *.pyc)
cp "$ROOT_DIR/main.py" "$ROOT_DIR/trigger_translate.py" "$ROOT_DIR/requirements.txt" "$ROOT_DIR/README.md" \
  "$STAGE_DIR/opt/desktranslate/"
cp -r "$ROOT_DIR/desk_translate" "$ROOT_DIR/assets" "$ROOT_DIR/browser_extension" "$ROOT_DIR/scripts" \
  "$STAGE_DIR/opt/desktranslate/"
find "$STAGE_DIR/opt/desktranslate" -name "__pycache__" -type d -exec rm -rf {} +
find "$STAGE_DIR/opt/desktranslate" -name "*.pyc" -delete

# Launcher binary in /usr/bin
cat > "$STAGE_DIR/usr/bin/desktranslate" << 'EOF'
#!/usr/bin/env bash
exec python3 /opt/desktranslate/main.py "$@"
EOF
chmod 755 "$STAGE_DIR/usr/bin/desktranslate"

# Desktop entry & icon
cp "$ROOT_DIR/assets/icon.png" "$STAGE_DIR/usr/share/icons/hicolor/256x256/apps/desktranslate.png"
cat > "$STAGE_DIR/usr/share/applications/desktranslate.desktop" << 'EOF'
[Desktop Entry]
Name=DeskTranslate
GenericName=Desktop Translation & Dictionary Workspace
Comment=Multilingual & Hanzi translator with sourced definitions and SQLite vocabulary database
Exec=/usr/bin/desktranslate --show
Icon=desktranslate
Terminal=false
Type=Application
Categories=Office;Utility;Education;
Keywords=translate;dictionary;hanzi;pinyin;
StartupNotify=true
EOF

# Debian package control file
INSTALLED_KB="$(du -sk "$STAGE_DIR/opt" | awk '{print $1}')"
cat > "$STAGE_DIR/DEBIAN/control" << EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_KB}
Depends: python3 (>= 3.10), python3-pyqt5, python3-requests
Maintainer: DeskTranslate Maintainers <caballerodelespejo123-netizen@users.noreply.github.com>
Description: DeskTranslate frosted desktop translator & Hanzi dictionary workspace
 Clean macOS/frost dual-pane translator featuring Hanzi polyphone readings,
 sourced multilingual dictionaries, 47 ancient scripts, LLM support, and an
 embedded SQLite query database with selective cleanup and multi-format export.
EOF

chmod 755 "$STAGE_DIR/DEBIAN"
chmod 644 "$STAGE_DIR/DEBIAN/control"
dpkg-deb --build --root-owner-group "$STAGE_DIR" "$DEB_OUT"

# Also build portable Linux .tar.gz archive (for Arch / Fedora / generic Linux)
PORTABLE_DIR="$ROOT_DIR/build/DeskTranslate-Linux-${VERSION}"
rm -rf "$PORTABLE_DIR"
mkdir -p "$PORTABLE_DIR"
cp -r "$STAGE_DIR/opt/desktranslate/"* "$PORTABLE_DIR/"
cat > "$PORTABLE_DIR/run.sh" << 'EOF'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$DIR/main.py" --show "$@"
EOF
chmod +x "$PORTABLE_DIR/run.sh"
tar -C "$ROOT_DIR/build" -czf "$TAR_OUT" "DeskTranslate-Linux-${VERSION}"

echo "Built Linux .deb:    $DEB_OUT"
echo "Built Linux .tar.gz: $TAR_OUT"
ls -lh "$DEB_OUT" "$TAR_OUT"
