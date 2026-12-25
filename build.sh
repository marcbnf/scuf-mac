#!/bin/bash
# Construit dist/SCUF-<version>.dmg, qui contient SCUF.app
#   ./build.sh 1.2.3
# PYTHON=... pour choisir l'interpreteur (avec requirements.txt et pyinstaller).
set -euo pipefail
cd "$(dirname "$0")"

VERSION="${1:-0.0.0}"
PYTHON="${PYTHON:-.venv/bin/python}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Version invalide : $VERSION" >&2; exit 1; }

# Assemblage hors du projet : dans Documents, macOS ajoute aux fichiers des
# attributs (Finder, iCloud) que codesign refuse.
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
APP="$STAGE/SCUF.app"
DMG="dist/SCUF-$VERSION.dmg"
rm -rf build dist
mkdir -p dist

"$PYTHON" -m PyInstaller --noconfirm --clean --windowed --name SCUF \
    --osx-bundle-identifier local.scuf-mac \
    --specpath build --distpath "$STAGE" --workpath build/work app.py
rm -rf "$STAGE/SCUF"  # copie intermediaire de PyInstaller

PLIST="$APP/Contents/Info.plist"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$PLIST"
plutil -replace CFBundleVersion -string "$VERSION" "$PLIST"
plutil -replace LSUIElement -bool true "$PLIST"  # barre des menus, pas de Dock

# Signature locale (ad hoc) : pas de compte developpeur Apple.
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SCUF $VERSION" -srcfolder "$STAGE" -format UDZO -ov "$DMG"
echo "OK : $DMG"
