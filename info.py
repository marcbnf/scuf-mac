"""Informations de la manette : identite USB, version interne, batterie.

L'interface de reglage (0xFF42) repond a des demandes de lecture au format des
appareils Corsair, decrit par les projets libres ckb-next et OpenLinkHub. SCUF
n'envoie que des lectures : aucun reglage de la manette n'est modifie.
"""
import threading
import time

import hid

import scuf

GET = (0x02, 0x08, 0x02)  # rapport 2, appareil relie directement, "lire"
# La frequence (0x01) et le programme d'amorcage (0x14) sont refuses par cette manette.
BATTERY, CHARGE, FIRMWARE = 0x0F, 0x10, 0x13
CHARGES = {0: "sur batterie", 1: "en charge", 2: "sur batterie", 3: "chargée"}
EVERY = 60  # s


def ask(device, prop):
    """Renvoie les octets de la reponse, ou None si la manette ne sait pas repondre."""
    device.write(bytes((*GET, prop)).ljust(64, b"\0"))
    limit = time.monotonic() + 0.3
    while time.monotonic() < limit:
        answer = device.read(64, 100)
        # Les autres rapports sont des notifications sans rapport avec la demande.
        if len(answer) >= 8 and answer[0] == 0x01 and answer[2] == 0x02:
            return bytes(answer[4:]) if answer[3] == 0 else None
    return None


def version(answer):
    return f"{answer[0]}.{answer[1]}.{answer[2] | answer[3] << 8}"


def read():
    """Renvoie {nom: valeur} pour ce que la manette fournit, {} si elle est absente."""
    with scuf.HID_LOCK:
        interfaces = hid.enumerate(scuf.VENDOR_ID, scuf.PRODUCT_ID)
        if not interfaces:
            return {}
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
        "Modèle": first["product_string"],
        "Fabricant": first["manufacturer_string"],
        "N° de série": first["serial_number"] or "non fourni",
        "Identifiant USB": f"{first['vendor_id']:04X}:{first['product_id']:04X}",
    }
    if not device:
        return found
    try:
        level, charge = ask(device, BATTERY), ask(device, CHARGE)
        if level:
            percent = (level[0] | level[1] << 8) / 10
            if percent <= 100:
                state = CHARGES.get(charge[0]) if charge else None
                found["Batterie"] = f"{percent:.0f} %" + (f", {state}" if state else "")
        firmware = ask(device, FIRMWARE)
        if firmware:
            found["Version interne"] = version(firmware)
    except OSError:
        pass  # debranchee pendant la lecture
    finally:
        device.close()
    return found


class Reader(threading.Thread):
    """Lit les informations a la connexion, puis une fois par minute."""

    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine, self.found = engine, {}

    def run(self):
        following = 0.0
        while not self.engine.stopping.wait(0.5):
            if not self.engine.connected:
                self.found, following = {}, 0.0
            elif time.monotonic() >= following:
                following = time.monotonic() + EVERY
                try:
                    self.found = read()
                except (OSError, ValueError):
                    self.found = {}
