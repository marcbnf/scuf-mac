"""Mise a jour depuis les releases GitHub.

Le .dmg telecharge ici n'est pas mis en quarantaine par macOS. En echange, SCUF
n'installe qu'une app signee avec son propre certificat.
"""
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO = "marcbnf/scuf-mac"
PAGE = f"https://github.com/{REPO}/releases/latest"
CERTIFICATE = "3C7F4760AAC8DCB45A50B343B1FF91B707F703EF"  # le meme que dans build.sh
REQUIREMENT = f'identifier "local.scuf-mac" and certificate leaf = H"{CERTIFICATE}"'
FAILED = "--update-failed"

# Attend la fin de SCUF, echange les deux apps, puis relance. En cas d'echec,
# l'ancienne version est remise en place.
SWAP = """
pid=$1 app=$2 new=$3 work=$4
n=0
while kill -0 "$pid" 2>/dev/null; do
    n=$((n + 1)); [ $n -gt 150 ] && { rm -rf "$work"; exit 1; }
    sleep 0.2
done
if mv "$app" "$work/old.app"; then
    if mv "$new" "$app"; then
        open "$app"; rm -rf "$work"; exit 0
    fi
    mv "$work/old.app" "$app" || exit 1  # ne pas effacer la seule copie
fi
open "$app" --args """ + FAILED + """
rm -rf "$work"
"""


class UpdateError(Exception):
    pass


def run(*command):
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    if result.returncode:
        raise UpdateError(result.stderr.decode(errors="replace").strip()[-300:]
                          or f"échec de {Path(command[0]).name}")
    return result.stdout


def fetch(path, accept, target=None):
    """Lit l'API publique de GitHub, sans compte."""
    output = ("-o", str(target)) if target else ()
    try:
        return run("/usr/bin/curl", "-fsSL", "--connect-timeout", "15", *output,
                   "-H", f"Accept: {accept}", f"https://api.github.com/{path}")
    except UpdateError as error:
        raise UpdateError(f"GitHub inaccessible : {error}") from error


def number(version):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(version))
    if not match:
        raise UpdateError(f"numéro de version inattendu : {version}")
    return tuple(map(int, match.groups()))


def check(current):
    """Renvoie la version plus recente que `current`, ou None."""
    try:
        release = json.loads(fetch(f"repos/{REPO}/releases/latest",
                                   "application/vnd.github+json"))
        version = release["tag_name"].removeprefix("v")
        if number(version) <= number(current):
            return None
        asset = next(a for a in release["assets"] if a["name"] == f"SCUF-{version}.dmg")
        return {"version": version, "id": int(asset["id"]), "digest": asset.get("digest")}
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration) as error:
        raise UpdateError("réponse inattendue de GitHub") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise UpdateError(str(error)) from error


def installed_app(executable):
    """L'app a remplacer, ou None si elle ne peut pas l'etre."""
    app = Path(executable).resolve().parents[2]
    movable = (app.suffix == ".app" and "AppTranslocation" not in app.parts
               and app.parts[1] != "Volumes" and os.access(app.parent, os.W_OK))
    return app if movable else None


def verify(app, version):
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", f"-R={REQUIREMENT}", str(app))
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleShortVersionString") != version:
        raise UpdateError("l'app téléchargée n'a pas la bonne version")


def install(update, app):
    """Telecharge, verifie et programme l'echange. L'appelant doit ensuite quitter."""
    work = None
    try:
        # A cote de l'app : l'echange final est un simple renommage.
        work = Path(tempfile.mkdtemp(prefix=".SCUF-", dir=app.parent))
        dmg, mount, new = work / "update.dmg", work / "dmg", work / "SCUF.app"
        fetch(f"repos/{REPO}/releases/assets/{update['id']}", "application/octet-stream", dmg)
        if update["digest"]:
            with open(dmg, "rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            if update["digest"] != f"sha256:{digest}":
                raise UpdateError("le téléchargement est abîmé")
        mount.mkdir()
        run("/usr/bin/hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint",
            str(mount), str(dmg))
        try:
            run("/usr/bin/ditto", str(mount / "SCUF.app"), str(new))
        finally:
            run("/usr/bin/hdiutil", "detach", "-force", str(mount))
        verify(new, update["version"])
        subprocess.Popen(
            ["/bin/sh", "-c", SWAP, "scuf-update", str(os.getpid()), str(app), str(new),
             str(work)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
    except (OSError, UpdateError, subprocess.TimeoutExpired) as error:
        if work and not os.path.ismount(work / "dmg"):
            shutil.rmtree(work, ignore_errors=True)
        raise UpdateError(str(error)) from error
