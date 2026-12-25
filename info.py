"""Informations de la manette : identite USB, version interne, batterie.

L'interface de reglage (0xFF42) repond a des demandes de lecture au format des
appareils Corsair, decrit par les projets libres ckb-next et OpenLinkHub. SCUF
n'envoie que des lectures : aucun reglage de la manette n'est modifie.
"""
import threading
import time

import hid

import scuf

# Destinataire d'une demande : l'appareil branche, ou la manette derriere le recepteur.
TARGETS = {scuf.CABLE: 0x08, scuf.RECEIVER: 0x09}
LINKS = {scuf.CABLE: "câble USB", scuf.RECEIVER: "sans fil"}
# La frequence (0x01) et le programme d'amorcage (0x14) sont refuses par cette manette.
BATTERY, CHARGE, FIRMWARE = 0x0F, 0x10, 0x13
CHARGES = {0: "sur batterie", 1: "en charge", 2: "sur batterie", 3: "chargée"}
CHARGING = (1, 3)
EVERY = 60  # s
LOW, REARM = 15, 20  # %


def ask(device, target, prop):
    """Renvoie les octets de la reponse, ou None si la manette ne sait pas repondre."""
    device.write(bytes((0x02, target, 0x02, prop)).ljust(64, b"\0"))  # 0x02 : lire
    limit = time.monotonic() + 0.3
    while time.monotonic() < limit:
        answer = device.read(64, 100)
        # Les autres rapports sont des notifications sans rapport avec la demande.
        if len(answer) >= 8 and answer[:3] == [0x01, target - 0x08, 0x02]:
            return bytes(answer[4:]) if answer[3] == 0 else None
    return None


def version(answer):
    return f"{answer[0]}.{answer[1]}.{answer[2] | answer[3] << 8}"


def read(product):
    """Renvoie ({nom: valeur}, batterie) pour ce que la manette fournit, ({}, None) si
    elle est absente. La batterie est (pourcentage, en charge) ou None."""
    with scuf.HID_LOCK:
        interfaces = hid.enumerate(scuf.VENDOR_ID, product)
        if not interfaces:
            return {}, None
        first = interfaces[0]
        path = next((i["path"] for i in interfaces
                     if (i["usage_page"], i["usage"]) == (0xFF42, 1)), None)
        device = hid.device() if path else None
        if device:
            try:
                device.open_path(path)
            except OSError:
                device = None  # reglages pris par une autre app, comme iCUE
    found = {
        "Modèle": "SCUF Envision Pro" if product == scuf.RECEIVER else first["product_string"],
        "Fabricant": first["manufacturer_string"],
        # Sans fil, macOS ne voit que le recepteur : c'est son numero.
        ("N° du récepteur" if product == scuf.RECEIVER else "N° de série"):
            first["serial_number"] or "non fourni",
        "Identifiant USB": f"{first['vendor_id']:04X}:{first['product_id']:04X}",
        "Connexion": LINKS[product],
    }
    battery = None
    if not device:
        return found, None
    try:
        target = TARGETS[product]
        level, charge = ask(device, target, BATTERY), ask(device, target, CHARGE)
        if level:
            percent = (level[0] | level[1] << 8) / 10
            if percent <= 100:
                battery = percent, bool(charge) and charge[0] in CHARGING
                state = CHARGES.get(charge[0]) if charge else None
                found["Batterie"] = f"{percent:.0f} %" + (f", {state}" if state else "")
        firmware = ask(device, target, FIRMWARE)
        if firmware:
            found["Version interne"] = version(firmware)
    except OSError:
        pass  # debranchee pendant la lecture
    finally:
        device.close()
    return found, battery


class LowBattery:
    """Decide quand prevenir : une seule fois par decharge, jamais en charge."""

    def __init__(self):
        self.low = self.told = False

    def update(self, battery):
        """Vrai s'il faut prevenir maintenant. None (manette absente) ne change rien."""
        if battery is None:
            return False
        percent, charging = battery
        self.low = percent < LOW and not charging
        if charging or percent >= REARM:
            self.told = False
        if not self.low or self.told:
            return False
        self.told = True
        return True


class Reader(threading.Thread):
    """Lit les informations a la connexion, puis une fois par minute."""

    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine, self.found, self.battery = engine, {}, None

    def run(self):
        following = 0.0
        while not self.engine.stopping.wait(0.5):
            if not self.engine.connected:
                self.found, self.battery, following = {}, None, 0.0
            elif time.monotonic() >= following:
                following = time.monotonic() + EVERY
                try:
                    self.found, self.battery = read(self.engine.product)
                except (OSError, ValueError):
                    self.found, self.battery = {}, None
