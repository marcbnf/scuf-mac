"""Profils de reglages, enregistres dans ~/Library/Application Support/SCUF."""
import copy
import json
import os
from pathlib import Path

import scuf

PATH = Path(os.environ.get("SCUF_CONFIG") or
            Path.home() / "Library/Application Support/SCUF/config.json")

# Codes de touches macOS : ils designent une POSITION. "w" est la touche Z en AZERTY.
KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "x": 7, "c": 8, "v": 9,
    "q": 12, "w": 13, "e": 14, "r": 15, "1": 18, "2": 19, "3": 20, "4": 21,
    "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "return": 36, "j": 38, "k": 40,
    "n": 45, "m": 46, "tab": 48, "space": 49, "escape": 53, "shift": 56,
    "control": 59, "left": 123, "right": 124, "down": 125, "up": 126,
}


# Reglages chiffres : minimum et maximum
LIMITS = {"mouse_speed": (200, 4000), "stick": (0.1, 0.9), "trigger": (0.05, 0.95)}
ENTRIES = ({name for names in scuf.BUTTON_BYTES.values() for name in names if name}
           | {f"{p}_{d}" for p in ("ls", "rs", "dpad") for d in ("up", "down", "left", "right")}
           | {"lt", "rt"})
ACTIONS = ({f"key:{code}" for code in range(128)}
           | {"mouse:left", "mouse:right", "mouse:middle", "scroll:up", "scroll:down"})


def keys(**names):
    return {entry: f"key:{KEYCODES[key]}" for entry, key in names.items()}


MOVE = keys(ls_up="w", ls_down="s", ls_left="a", ls_right="d")
ARROWS = {f"{p}_{d}": f"key:{KEYCODES[d]}" for p in ("rs", "dpad")
          for d in ("up", "down", "left", "right")}
GAME = MOVE | ARROWS | keys(
    a="space", b="c", x="r", y="f", lb="q", rb="e", lt="shift", rt="return",
    l3="control", r3="v", view="tab", menu="escape",
    dpad_up="1", dpad_right="2", dpad_down="3", dpad_left="4",
    g1="5", g2="6", g3="7", g4="8", g5="9",
    p1="g", p2="h", p3="j", p4="k", sax_left="n", sax_right="m")


def new_profile(mapping=GAME, mouse_sticks=()):
    return {"map": dict(mapping), "mouse_sticks": list(mouse_sticks),
            "stick": 0.5, "trigger": 0.3, "mouse_speed": 1400}


def checked(data):
    """Copie d'un profil lu dans un fichier, ou ValueError s'il n'est pas valable."""
    try:
        profile = new_profile(data["map"], data.get("mouse_sticks", ()))
        for key, (low, high) in LIMITS.items():
            profile[key] = data.get(key, profile[key])
            if not low <= profile[key] <= high:
                raise ValueError(f"{key} hors limites")
        if not (profile["map"].keys() <= ENTRIES and set(profile["map"].values()) <= ACTIONS
                and set(profile["mouse_sticks"]) <= {"ls", "rs"}):
            raise ValueError("entrée ou action inconnue")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("ce n'est pas un profil SCUF") from error
    return profile


def defaults():
    return {"current": "Jeu clavier + souris", "profiles": {
        "Jeu clavier + souris": new_profile(
            GAME | {"rt": "mouse:left", "lt": "mouse:right"}, ["rs"]),
        "Jeu clavier": new_profile(),
        "Menus et bureau": new_profile(
            ARROWS | {f"ls_{d}": f"key:{KEYCODES[d]}" for d in ("up", "down", "left", "right")}
            | keys(a="return", b="escape", x="space", y="tab", menu="escape")
            | {"rt": "mouse:left", "lt": "mouse:right", "r3": "mouse:left",
               "lb": "scroll:up", "rb": "scroll:down"}, ["rs"]),
    }}


class Config:
    def __init__(self, path=PATH):
        self.path = Path(path)
        self.first_launch = not self.path.exists()
        self.data = defaults()
        if not self.first_launch:
            try:
                data = json.loads(self.path.read_text())
                profiles = {name: checked(p) for name, p in data["profiles"].items()}
                self.data = {"current": data["current"], "profiles": profiles}
                profiles[data["current"]]
            except (ValueError, KeyError, TypeError, AttributeError):
                # Fichier illisible : on le garde de cote plutot que de l'ecraser.
                self.path.replace(self.path.with_suffix(".illisible.json"))
                self.data = defaults()

    @property
    def names(self):
        return list(self.data["profiles"])

    @property
    def current(self):
        return self.data["current"]

    @property
    def profile(self):
        return self.data["profiles"][self.current]

    def select(self, name):
        if name in self.data["profiles"]:
            self.data["current"] = name
            self.save()

    def free_name(self, name):
        """Nom propre et pas encore pris."""
        base, n = " ".join(str(name).split()) or "Profil", 2
        name = base
        while name in self.data["profiles"]:
            name, n = f"{base} {n}", n + 1
        return name

    def add(self, name, profile):
        name = self.free_name(name)
        self.data["profiles"][name] = profile
        self.select(name)

    def create(self, name):
        self.add(name, new_profile({}))

    def duplicate(self, name):
        self.add(name, copy.deepcopy(self.profile))

    def rename(self, name):
        old = self.current
        if " ".join(name.split()) in ("", old):
            return
        name = self.free_name(name)
        self.data["profiles"] = {name if n == old else n: p  # garde l'ordre
                                 for n, p in self.data["profiles"].items()}
        self.select(name)

    def export_to(self, path):
        Path(path).write_text(json.dumps(
            {"scuf_profile": 1, "name": self.current, "profile": self.profile},
            ensure_ascii=False, indent=2), encoding="utf-8")

    def import_from(self, path):
        """Ajoute le profil du fichier, sans jamais remplacer un profil existant."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (ValueError, RecursionError) as error:
            raise ValueError("ce n'est pas un profil SCUF") from error
        if not isinstance(data, dict) or data.get("scuf_profile") != 1:
            raise ValueError("ce n'est pas un profil SCUF")
        self.add(data.get("name", ""), checked(data.get("profile")))

    def delete(self):
        if len(self.data["profiles"]) > 1:
            del self.data["profiles"][self.current]
            self.select(self.names[0])

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2))
        temporary.replace(self.path)
