#!/bin/bash
# Cree un trousseau temporaire avec le certificat de signature, pour build.sh :
#   SIGN_P12_BASE64=... SIGN_P12_PASSWORD=... ./keychain.sh /chemin/scuf.keychain-db
set -euo pipefail
: "${SIGN_P12_BASE64:?certificat absent}" "${SIGN_P12_PASSWORD:?mot de passe absent}"
KEYCHAIN="$1"
P12="$(mktemp)"
trap 'rm -f "$P12"' EXIT
base64 --decode <<< "$SIGN_P12_BASE64" > "$P12"

PASSWORD="$(uuidgen)"  # le trousseau ne sert qu'a ce build
security create-keychain -p "$PASSWORD" "$KEYCHAIN"
security set-keychain-settings -lut 3600 "$KEYCHAIN"
security unlock-keychain -p "$PASSWORD" "$KEYCHAIN"
security import "$P12" -f pkcs12 -k "$KEYCHAIN" -P "$SIGN_P12_PASSWORD" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple: -s -k "$PASSWORD" "$KEYCHAIN" > /dev/null

# macOS 15 (GitHub) ne cherche que dans les trousseaux de cette liste. Sur un Mac
# personnel, on n'y touche pas : --keychain suffit sur macOS 27.
if [ -n "${GITHUB_ACTIONS:-}" ]; then
    security list-keychains -d user -s "$KEYCHAIN" login.keychain-db
fi
