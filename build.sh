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

"$PYTHON" -m PyInstaller --noconfirm --clean --onefile --console \
    --name scuf --specpath build --distpath build/bin --workpath build/work scuf.py

mkdir -p "$APP/Contents/MacOS"
cp -X build/bin/scuf "$APP/Contents/MacOS/scuf"

# scuf.py est un programme en ligne de commande : l'app l'ouvre dans le
# Terminal, pour voir ses messages et pouvoir le quitter avec Ctrl+C.
cat > "$APP/Contents/MacOS/launcher" <<'EOF'
#!/bin/bash
exec /usr/bin/open -a Terminal "$(cd "$(dirname "$0")" && pwd)/scuf"
EOF
chmod +x "$APP/Contents/MacOS/launcher"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>SCUF</string>
    <key>CFBundleIdentifier</key><string>local.scuf-mac</string>
    <key>CFBundleExecutable</key><string>launcher</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$VERSION</string>
    <key>CFBundleVersion</key><string>$VERSION</string>
    <key>LSArchitecturePriority</key><array><string>$(uname -m)</string></array>
</dict>
</plist>
EOF

# Signature locale (ad hoc) : pas de compte developpeur Apple.
codesign --force --sign - "$APP/Contents/MacOS/scuf"
codesign --force --sign - "$APP"
codesign --verify --deep --strict "$APP"

ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SCUF $VERSION" -srcfolder "$STAGE" -format UDZO -ov "$DMG"
echo "OK : $DMG"
