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

# macOS rattache l'autorisation "Ignorer les protections" a la signature. Avec
# toujours le meme certificat, elle survit aux mises a jour. Sans SIGN_KEYCHAIN
# (voir keychain.sh), signature ad hoc : l'app marche, l'autorisation est a refaire.
CERTIFICATE="3C7F4760AAC8DCB45A50B343B1FF91B707F703EF"
if [ -n "${SIGN_KEYCHAIN:-}" ]; then
    codesign --force --deep --keychain "$SIGN_KEYCHAIN" --sign "$CERTIFICATE" "$APP"
    codesign --verify --strict \
        -R="identifier \"local.scuf-mac\" and certificate leaf = H\"$CERTIFICATE\"" "$APP"
else
    codesign --force --deep --sign - "$APP"
fi
codesign --verify --deep --strict "$APP"

ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SCUF $VERSION" -srcfolder "$STAGE" -format UDZO -ov "$DMG"
echo "OK : $DMG"
