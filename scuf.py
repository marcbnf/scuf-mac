#!/usr/bin/env python3
"""Lecture de la SCUF Envision Pro (cable USB ou recepteur sans fil) et envoi clavier/souris, pour macOS.

    python3 scuf.py --test   affiche les entrees detectees, n'envoie rien

L'application (barre des menus et fenetre de reglages) est dans app.py.
"""
import math
import signal
import sys
import threading
import time

import hid  # ici et non dans le fil du moteur : hidapi doit se fermer dans le fil principal

VENDOR_ID, REPORT_ID = 0x2E95, 0x06
CABLE, RECEIVER = 0x434D, 0x434E  # le cable passe avant le recepteur
RECEIVER_ALONE = 0x5046  # identifiant que prend le recepteur quand la manette est eteinte
OFF = "Manette éteinte ou hors de portée"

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
NEUTRAL = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0, "lt": 0.0, "rt": 0.0}

HID_LOCK = threading.Lock()  # hidapi ne liste les manettes que dans un fil a la fois
MOUSE_DEADZONE = 0.12
MOUSE_INTERVAL = 0.004   # s, au plus 250 deplacements par seconde
SILENCE = 0.5            # s, en sans-fil : la manette allumee envoie sans arret
SCROLL_INTERVAL = 0.08   # s, repetition de la molette


def decode(report):
    """Renvoie (boutons, axes), ou None si autre rapport. Axe y negatif = haut."""
    if len(report) < 16 or report[0] != REPORT_ID:
        return None
    buttons = {name for byte, names in BUTTON_BYTES.items()
               for bit, name in enumerate(names) if name and report[byte] >> bit & 1}
    hat = report[11] >> 4
    if hat < 8:
        buttons.update("dpad_" + d for d in HAT[hat])

    def axis(i):
        value = int.from_bytes(bytes(report[i:i + 2]), "little", signed=True)
        return max(-1.0, value / 32767)

    return buttons, {
        "lx": axis(1), "ly": axis(3), "rx": axis(5), "ry": axis(7),
        "lt": (report[9] | (report[10] & 0x03) << 8) / 1023,
        "rt": (report[10] >> 2 | (report[11] & 0x0F) << 6) / 1023,
    }


def directions(axes, stick, trigger):
    """Sticks et gachettes vus comme des boutons, selon les seuils."""
    active = {name for name in ("lt", "rt") if axes[name] > trigger}
    for side in "lr":
        x, y = axes[side + "x"], axes[side + "y"]
        for name, value in (("left", -x), ("right", x), ("up", -y), ("down", y)):
            if value > stick:
                active.add(f"{side}s_{name}")
    return active


class EchoFilter:
    """Les palettes et boutons SAX declenchent aussi un bouton standard
    (reglage d'usine). On masque ce doublon tant que la palette est tenue."""

    def __init__(self):
        self.previous = set()
        self.hidden = {}

    def apply(self, active):
        rose = (active - self.previous) & set(BUTTON_BYTES[12])
        for extra in EXTRAS:
            if extra not in active:
                self.hidden.pop(extra, None)
            elif extra not in self.previous:
                self.hidden[extra] = rose
        self.previous = active
        return active.difference(*self.hidden.values())


def trusted():
    """Vrai si macOS autorise ce programme a envoyer des touches."""
    from ApplicationServices import AXIsProcessTrusted
    return AXIsProcessTrusted()


class Output:
    """Envoie les actions : "key:<code>", "mouse:left|right|middle", "scroll:up|down"."""

    def __init__(self):
        import Quartz as Q
        self.Q = Q
        self.buttons = {
            "left": (Q.kCGMouseButtonLeft, Q.kCGEventLeftMouseDown,
                     Q.kCGEventLeftMouseUp, Q.kCGEventLeftMouseDragged),
            "right": (Q.kCGMouseButtonRight, Q.kCGEventRightMouseDown,
                      Q.kCGEventRightMouseUp, Q.kCGEventRightMouseDragged),
            "middle": (Q.kCGMouseButtonCenter, Q.kCGEventOtherMouseDown,
                       Q.kCGEventOtherMouseUp, Q.kCGEventOtherMouseDragged),
        }
        self.dragging = []

    def post(self, event):
        self.Q.CGEventPost(self.Q.kCGHIDEventTap, event)

    def position(self):
        return self.Q.CGEventGetLocation(self.Q.CGEventCreate(None))

    def press(self, action, down):
        kind, value = action.split(":")
        if kind == "key":
            self.post(self.Q.CGEventCreateKeyboardEvent(None, int(value), down))
        elif kind == "mouse":
            button, pressed, released, _ = self.buttons[value]
            event = self.Q.CGEventCreateMouseEvent(
                None, pressed if down else released, self.position(), button)
            self.Q.CGEventSetIntegerValueField(event, self.Q.kCGMouseEventClickState, 1)
            self.post(event)
            if down:
                self.dragging.append(value)
            elif value in self.dragging:
                self.dragging.remove(value)

    def scroll(self, direction):
        self.post(self.Q.CGEventCreateScrollWheelEvent(
            None, self.Q.kCGScrollEventUnitLine, 1, 1 if direction == "up" else -1))

    def move(self, dx, dy):
        button, kind = self.Q.kCGMouseButtonLeft, self.Q.kCGEventMouseMoved
        if self.dragging:
            button, _, _, kind = self.buttons[self.dragging[0]]
        x, y = self.position()
        event = self.Q.CGEventCreateMouseEvent(None, kind, (x + dx, y + dy), button)
        # Les jeux qui capturent la souris lisent ces ecarts, pas la position.
        self.Q.CGEventSetIntegerValueField(event, self.Q.kCGMouseEventDeltaX, dx)
        self.Q.CGEventSetIntegerValueField(event, self.Q.kCGMouseEventDeltaY, dy)
        self.post(event)


def open_controller():
    """Renvoie (interface de jeu, CABLE ou RECEIVER), ou (None, None)."""
    with HID_LOCK:
        for product in (CABLE, RECEIVER):
            for info in hid.enumerate(VENDOR_ID, product):
                # l'interface de jeu s'annonce en 0xFF58 (ou Game Pad 0x01/0x05)
                if info["usage_page"] == 0xFF58 or (info["usage_page"], info["usage"]) == (1, 5):
                    device = hid.device()
                    device.open_path(info["path"])
                    return device, product
    return None, None


def receiver_alone():
    with HID_LOCK:
        return bool(hid.enumerate(VENDOR_ID, RECEIVER_ALONE))


class Engine(threading.Thread):
    """Lit la manette et applique `profile` (voir config.py) dans son propre fil.

    `enabled` a faux libere la manette ; `sending` a faux la lit sans rien envoyer.
    """

    def __init__(self, profile, output):
        super().__init__(daemon=True)
        self.profile, self.output = profile, output
        self.enabled, self.sending = True, False
        self.connected, self.status = False, ""
        self.active, self.axes = set(), dict(NEUTRAL)
        self.stopping = threading.Event()
        self.held = set()
        self.last_move, self.last_scroll = None, 0.0
        self.rest = [0.0, 0.0]
        self.echo = EchoFilter()
        self.device = self.product = None
        self.heard = 0.0  # dernier rapport recu

    def stop(self):
        self.stopping.set()

    def feed(self, report):
        state = decode(report)
        if state:
            buttons, axes = state
            self.axes = axes
            self.active = self.echo.apply(buttons) | directions(
                axes, self.profile["stick"], self.profile["trigger"])

    def wanted(self):
        """Actions a tenir. Un stick en mode souris n'utilise pas ses 4 directions."""
        mouse = tuple(self.profile["mouse_sticks"])
        return {action for name in self.active
                if not (mouse and name.startswith(mouse))
                and (action := self.profile["map"].get(name))}

    def velocity(self):
        """Vitesse de la souris, en points par seconde."""
        vx = vy = 0.0
        for stick in list(self.profile["mouse_sticks"]):
            x, y = self.axes[stick[0] + "x"], self.axes[stick[0] + "y"]
            size = math.hypot(x, y)
            if size > MOUSE_DEADZONE:
                push = min(1.0, (size - MOUSE_DEADZONE) / (1 - MOUSE_DEADZONE))
                speed = self.profile["mouse_speed"] * push ** 1.7
                vx += x / size * speed
                vy += y / size * speed
        return vx, vy

    def emit(self, now):
        """Envoie ce qui a change. Renvoie vrai s'il faut revenir vite (souris, molette)."""
        sending = self.sending
        wanted = self.wanted() if sending else set()
        for action in self.held - wanted:
            self.output.press(action, False)
        for action in wanted - self.held:
            self.output.press(action, True)
        self.held = wanted

        scrolls = [a.split(":")[1] for a in wanted if a.startswith("scroll:")]
        if scrolls and now - self.last_scroll >= SCROLL_INTERVAL:
            self.last_scroll = now
            for direction in scrolls:
                self.output.scroll(direction)

        vx, vy = self.velocity() if sending else (0.0, 0.0)
        if not (vx or vy):
            self.rest, self.last_move = [0.0, 0.0], None
        elif self.last_move is None:
            self.last_move = now  # debut du mouvement
        elif now - self.last_move >= MOUSE_INTERVAL:
            elapsed = min(now - self.last_move, 0.05)
            self.last_move = now
            x, y = self.rest[0] + vx * elapsed, self.rest[1] + vy * elapsed
            dx, dy = int(x), int(y)
            self.rest = [x - dx, y - dy]
            if dx or dy:
                self.output.move(dx, dy)
        return bool(scrolls or vx or vy)

    def release(self):
        """Relache tout et oublie l'etat de la manette."""
        for action in self.held:
            self.output.press(action, False)
        self.held = set()
        self.active, self.axes, self.echo = set(), dict(NEUTRAL), EchoFilter()
        self.connected = False
        if self.device:
            self.device.close()
        self.device = None

    def run(self):
        try:
            while not self.stopping.is_set():
                if not self.enabled:
                    self.release()
                    self.status = "En pause, manette libérée"
                    self.stopping.wait(0.2)
                    continue
                try:
                    if self.device is None:
                        self.device, self.product = open_controller()
                        if self.device is None:
                            self.status = OFF if receiver_alone() else (
                                "Manette introuvable (branchez le câble ou le récepteur)")
                            self.stopping.wait(1)
                            continue
                        self.heard, busy = time.monotonic(), False
                        if self.product == CABLE:
                            self.connected, self.status = True, "Manette connectée"
                    report = self.device.read(64, 4 if busy else 100)  # [] si rien
                except OSError:
                    self.release()
                    self.status = "Manette débranchée ou utilisée par une autre app"
                    self.stopping.wait(1)
                    continue
                now = time.monotonic()
                if report:
                    self.heard = now
                    if not self.connected:
                        self.connected, self.status = True, "Manette connectée sans fil"
                    self.feed(report)
                elif self.product == RECEIVER and now - self.heard > SILENCE:
                    # Eteinte ou hors de portee : on relache tout, puis on cherche
                    # a nouveau, car elle est peut-etre passee sur le cable.
                    self.release()
                    self.status = OFF
                    self.stopping.wait(0.5)
                    continue
                busy = self.emit(now)
        except Exception as error:
            self.status = f"Erreur : {error}"
            raise
        finally:
            self.release()  # aucune touche ne doit rester enfoncee


def test():
    """Affiche les entrees, sans rien envoyer."""
    from config import new_profile
    engine = Engine(new_profile(), None)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: engine.stop())
    engine.start()
    shown = status = None
    while engine.is_alive():
        if engine.status != status:
            status = engine.status
            print(status, flush=True)
        if engine.active != shown:
            shown = engine.active
            print(", ".join(sorted(shown)) or "-", flush=True)
        engine.join(0.01)


if __name__ == "__main__":
    if "--test" not in sys.argv[1:]:
        sys.exit(__doc__)
    test()
