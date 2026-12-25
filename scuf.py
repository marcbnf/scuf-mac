#!/usr/bin/env python3
"""SCUF Envision Pro (cable USB) -> touches clavier, pour macOS.

    python3 scuf.py --test   affiche les boutons detectes, n'envoie aucune touche
    python3 scuf.py          envoie les touches (Ctrl+C pour quitter)
"""
import signal
import sys
import threading

VENDOR_ID, PRODUCT_ID, REPORT_ID = 0x2E95, 0x434D, 0x06

# ---------------------------------------------------------------- A MODIFIER
# Entree -> touche. Les noms de lettres designent la POSITION sur un clavier
# QWERTY : sur un clavier AZERTY, "w" est la touche Z, "a" la touche Q.
# Supprimez une ligne pour desactiver une entree.
MAPPING = {
    # stick gauche (ZQSD en AZERTY), stick droit (fleches)
    "ls_up": "w", "ls_down": "s", "ls_left": "a", "ls_right": "d",
    "rs_up": "up", "rs_down": "down", "rs_left": "left", "rs_right": "right",
    "a": "space", "b": "c", "x": "r", "y": "f",
    "lb": "q", "rb": "e", "lt": "shift", "rt": "return",
    "l3": "control", "r3": "v", "view": "tab", "menu": "escape",
    "dpad_up": "1", "dpad_right": "2", "dpad_down": "3", "dpad_left": "4",
    "g1": "5", "g2": "6", "g3": "7", "g4": "8", "g5": "9",
    "p1": "g", "p2": "h", "p3": "j", "p4": "k",
    "sax_left": "n", "sax_right": "m",
}
STICK_THRESHOLD = 0.5    # 0 a 1
TRIGGER_THRESHOLD = 0.3  # 0 a 1
# ----------------------------------------------------------------------------

# Codes de touches macOS (positions physiques)
KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8,
    "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26,
    "8": 28, "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "return": 36,
    "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, "tab": 48, "space": 49,
    "escape": 53, "shift": 56, "option": 58, "control": 59,
    "left": 123, "right": 124, "down": 125, "up": 126,
}

# octet du rapport -> noms des bits, du bit 0 au bit 7
BUTTON_BYTES = {
    12: ("a", "b", "x", "y", "lb", "rb", "view", "menu"),
    13: ("l3", "r3", "home", "g1", "g2", "g3", "g4", "g5"),
    14: ("profile", None, None, "p1", "p2", "p4", "p3", "sax_left"),
    15: ("sax_right",),
}
HAT = (("up",), ("up", "right"), ("right",), ("down", "right"),
       ("down",), ("down", "left"), ("left",), ("up", "left"))
EXTRAS = ("p1", "p2", "p3", "p4", "sax_left", "sax_right")


def decode(report):
    """Renvoie l'ensemble des entrees actives, ou None si autre rapport."""
    if len(report) < 16 or report[0] != REPORT_ID:
        return None
    active = set()
    for byte, names in BUTTON_BYTES.items():
        for bit, name in enumerate(names):
            if name and report[byte] >> bit & 1:
                active.add(name)

    hat = report[11] >> 4
    if hat < 8:
        active.update("dpad_" + d for d in HAT[hat])

    def axis(i):
        return int.from_bytes(bytes(report[i:i + 2]), "little", signed=True) / 32767

    for prefix, i in (("ls", 1), ("rs", 5)):
        x, y = axis(i), axis(i + 2)  # y negatif = haut
        for name, value in (("left", -x), ("right", x), ("up", -y), ("down", y)):
            if value > STICK_THRESHOLD:
                active.add(f"{prefix}_{name}")

    lt = report[9] | (report[10] & 0x03) << 8
    rt = report[10] >> 2 | (report[11] & 0x0F) << 6
    if lt / 1023 > TRIGGER_THRESHOLD:
        active.add("lt")
    if rt / 1023 > TRIGGER_THRESHOLD:
        active.add("rt")
    return active


class EchoFilter:
    """Les palettes et boutons SAX declenchent aussi un bouton standard
    (reglage d'usine). On masque ce doublon tant que la palette est tenue."""

    def __init__(self):
        self.previous = set()
        self.hidden = {}

    def apply(self, active):
        buttons = set(BUTTON_BYTES[12])
        rose = (active - self.previous) & buttons
        for extra in EXTRAS:
            if extra not in active:
                self.hidden.pop(extra, None)
            elif extra not in self.previous:
                self.hidden[extra] = rose
        self.previous = active
        return active.difference(*self.hidden.values())


def keys_for(active):
    return {MAPPING[name] for name in active if name in MAPPING}


def trusted():
    """Vrai si macOS autorise ce programme a envoyer des touches."""
    from ApplicationServices import AXIsProcessTrusted
    return AXIsProcessTrusted()


def quartz_sender():
    import Quartz

    def send(key, down):
        event = Quartz.CGEventCreateKeyboardEvent(None, KEYCODES[key], down)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
    return send


def open_controller():
    import hid
    for info in hid.enumerate(VENDOR_ID, PRODUCT_ID):
        # l'interface de jeu s'annonce en 0xFF58 (ou Game Pad 0x01/0x05)
        if info["usage_page"] == 0xFF58 or (info["usage_page"], info["usage"]) == (1, 5):
            device = hid.device()
            device.open_path(info["path"])
            return device
    return None


def run(stop, test=False, status=print):
    """Lit la manette jusqu'a ce que `stop` (threading.Event) soit active."""
    unknown = set(MAPPING.values()) - set(KEYCODES)
    if unknown:
        raise ValueError(f"Touches inconnues dans MAPPING : {', '.join(sorted(unknown))}")
    send = None if test else quartz_sender()
    device, down, shown, echo = None, set(), set(), EchoFilter()

    def set_keys(wanted):
        nonlocal down
        if send:
            for key in down - wanted:
                send(key, False)
            for key in wanted - down:
                send(key, True)
        down = wanted

    try:
        while not stop.is_set():
            try:
                if device is None:
                    device = open_controller()
                    if device is None:
                        status("Manette introuvable (branchez-la en USB)")
                        stop.wait(2)
                        continue
                    status("Manette connectee")
                report = device.read(64, 500)  # [] si rien de nouveau
            except OSError as error:
                status(f"Manette deconnectee ou inaccessible : {error}")
                set_keys(set())
                if device:
                    device.close()
                device, echo = None, EchoFilter()
                stop.wait(2)
                continue
            active = decode(report)
            if active is None:
                continue
            active = echo.apply(active)
            set_keys(keys_for(active))
            if test and active != shown:
                print(", ".join(sorted(active)) or "-", flush=True)
                shown = active
    finally:
        set_keys(set())  # aucune touche ne doit rester enfoncee
        if device:
            device.close()


def main():
    test = "--test" in sys.argv[1:]
    if not test and not trusted():
        sys.exit("Autorisez le Terminal dans Reglages Systeme > Confidentialite "
                 "et securite > Ignorer les protections du systeme et des apps "
                 "(Accessibilite avant macOS 27), puis relancez.")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.set())
    run(stop, test)
    print("\nArret.")


if __name__ == "__main__":
    main()
