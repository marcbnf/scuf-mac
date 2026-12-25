"""Fenetre de reglages : la manette en direct a gauche, les actions a droite."""
import objc
import Quartz
from AppKit import (
    NSAlert, NSAlertFirstButtonReturn, NSModalResponseOK, NSOpenPanel, NSSavePanel,
    NSStepper, NSTextAlignmentRight, NSApplication, NSBackingStoreBuffered, NSBezierPath,
    NSColor, NSEvent, NSEventMaskFlagsChanged, NSEventMaskKeyDown,
    NSEventModifierFlagDeviceIndependentFlagsMask, NSEventTypeKeyDown, NSFont,
    NSFontAttributeName, NSForegroundColorAttributeName, NSMakeRect, NSMenuItem,
    NSPopUpButton, NSScrollView, NSSlider, NSTextField, NSView, NSWindow,
    NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable, NSWindowStyleMaskTitled)
from Foundation import NSObject, NSString

from config import LIMITS

SECTIONS = (
    ("Stick gauche", (("ls_up", "Haut"), ("ls_down", "Bas"),
                      ("ls_left", "Gauche"), ("ls_right", "Droite"))),
    ("Stick droit", (("rs_up", "Haut"), ("rs_down", "Bas"),
                     ("rs_left", "Gauche"), ("rs_right", "Droite"))),
    ("Boutons", (("a", "A"), ("b", "B"), ("x", "X"), ("y", "Y"))),
    ("Croix", (("dpad_up", "Haut"), ("dpad_down", "Bas"),
               ("dpad_left", "Gauche"), ("dpad_right", "Droite"))),
    ("Gâchettes et sticks", (("lb", "LB"), ("rb", "RB"), ("lt", "LT"), ("rt", "RT"),
                             ("l3", "Clic stick gauche"), ("r3", "Clic stick droit"))),
    ("Centre", (("view", "View"), ("menu", "Menu"), ("home", "Home"))),
    ("Touches G", tuple((f"g{i}", f"G{i}") for i in range(1, 6))),
    ("Palettes et SAX", (("p1", "P1"), ("p2", "P2"), ("p3", "P3"), ("p4", "P4"),
                         ("sax_left", "SAX gauche"), ("sax_right", "SAX droit"))),
)
HEIGHT = 685
PROFILE_ACTIONS = (
    ("Nouveau…", "create:"), ("Dupliquer…", "duplicate:"), ("Renommer…", "rename:"),
    ("Supprimer…", "remove:"), (None, None),
    ("Importer…", "importProfile:"), ("Exporter…", "exportProfile:"))
STICKS = {"Stick gauche": "ls", "Stick droit": "rs"}
ACTIONS = (("mouse:left", "Clic gauche"), ("mouse:right", "Clic droit"),
           ("mouse:middle", "Clic milieu"), ("scroll:up", "Molette haut"),
           ("scroll:down", "Molette bas"))
SPECIAL_KEYS = {
    36: "Entrée", 48: "Tab", 49: "Espace", 51: "Effacer", 53: "Échap", 54: "Cmd droite",
    55: "Cmd", 56: "Maj", 57: "Verr. maj", 58: "Option", 59: "Ctrl", 60: "Maj droite",
    61: "Option droite", 62: "Ctrl droite", 63: "Fn", 76: "Entrée (pavé)", 115: "Début",
    116: "Page haut", 117: "Suppr", 119: "Fin", 121: "Page bas",
    123: "←", 124: "→", 125: "↓", 126: "↑",
    122: "F1", 120: "F2", 99: "F3", 118: "F4", 96: "F5", 97: "F6", 98: "F7", 100: "F8",
    101: "F9", 109: "F10", 103: "F11", 111: "F12",
}
KEYPAD = {65, 67, 69, 75, 78, 81, 82, 83, 84, 85, 86, 87, 88, 89, 91, 92}


def action_label(action):
    """Nom d'une action, selon la disposition du clavier (AZERTY, QWERTY...)."""
    if not action:
        return "Aucune"
    if action in dict(ACTIONS):
        return dict(ACTIONS)[action]
    code = int(action.split(":")[1])
    if code in SPECIAL_KEYS:
        return "Touche " + SPECIAL_KEYS[code]
    event = Quartz.CGEventCreateKeyboardEvent(None, code, True)
    Quartz.CGEventSetFlags(event, 0)
    _, text = Quartz.CGEventKeyboardGetUnicodeString(event, 4, None, None)
    text = (text or "").strip()
    name = text.upper() if text.isprintable() and text else f"n° {code}"
    return f"Touche {name}" + (" (pavé)" if code in KEYPAD else "")


def text(string, x, y, size, color, centered=True):
    string = NSString.stringWithString_(string)
    style = {NSFontAttributeName: NSFont.boldSystemFontOfSize_(size),
             NSForegroundColorAttributeName: color}
    if centered:
        box = string.sizeWithAttributes_(style)
        x, y = x - box.width / 2, y - box.height / 2
    string.drawAtPoint_withAttributes_((x, y), style)


class FlippedView(NSView):
    def isFlipped(self):
        return True


class ControllerView(NSView):
    """Dessin de la manette (460 x 340), rafraichi avec l'etat du moteur."""
    engine = None

    ROUND = {"a": (345, 152), "b": (371, 126), "x": (319, 126), "y": (345, 100),
             "view": (196, 100), "menu": (264, 100), "home": (230, 78)}
    BOXES = {"lb": (85, 38, 80, 18), "rb": (295, 38, 80, 18),
             "sax_left": (172, 38, 36, 18), "sax_right": (252, 38, 36, 18),
             "dpad_up": (161, 164, 18, 20), "dpad_down": (161, 202, 18, 20),
             "dpad_left": (141, 184, 20, 18), "dpad_right": (179, 184, 20, 18),
             "p1": (120, 306, 46, 22), "p2": (178, 306, 46, 22),
             "p3": (236, 306, 46, 22), "p4": (294, 306, 46, 22),
             **{f"g{i}": (156 + 30 * (i - 1), 238, 26, 16) for i in range(1, 6)}}
    LABELS = {"sax_left": "S1", "sax_right": "S2", "view": "⧉", "menu": "≡", "home": "⌂",
              "dpad_up": "", "dpad_down": "", "dpad_left": "", "dpad_right": ""}

    def isFlipped(self):
        return True

    @objc.python_method
    def shape(self, path, on):
        (NSColor.controlAccentColor() if on else NSColor.controlBackgroundColor()).setFill()
        path.fill()
        NSColor.tertiaryLabelColor().setStroke()
        path.stroke()

    def drawRect_(self, _):
        active, axes = self.engine.active, self.engine.axes
        ink, lit = NSColor.labelColor(), NSColor.whiteColor()

        body = NSBezierPath.bezierPath()
        body.moveToPoint_((95, 62))
        body.lineToPoint_((365, 62))
        for end, c1, c2 in (((428, 150), (405, 62), (418, 100)),
                            ((405, 288), (440, 205), (448, 290)),
                            ((310, 262), (370, 286), (350, 262)),
                            ((150, 262), (270, 262), (190, 262)),
                            ((55, 288), (110, 262), (90, 286)),
                            ((32, 150), (12, 290), (20, 205)),
                            ((95, 62), (42, 100), (55, 62))):
            body.curveToPoint_controlPoint1_controlPoint2_(end, c1, c2)
        NSColor.quaternaryLabelColor().setFill()
        body.fill()

        for name, x in (("lt", 85), ("rt", 295)):  # gachettes : remplies selon la pression
            box = NSMakeRect(x, 8, 80, 24)
            self.shape(NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(box, 6, 6), False)
            NSColor.controlAccentColor().setFill()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(x, 8, 80 * axes[name], 24), 6, 6).fill()
            text(name.upper(), x + 40, 20, 11, ink)

        for name, (x, y, w, h) in self.BOXES.items():
            on = name in active
            self.shape(NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(x, y, w, h), 5, 5), on)
            text(self.LABELS.get(name, name.upper()), x + w / 2, y + h / 2, 10,
                 lit if on else ink)
        for name, (x, y) in self.ROUND.items():
            on = name in active
            self.shape(NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(x - 13, y - 13, 26, 26)), on)
            text(self.LABELS.get(name, name.upper()), x, y, 11, lit if on else ink)

        for side, click, cx, cy in (("l", "l3", 105, 126), ("r", "r3", 290, 193)):
            self.shape(NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(cx - 32, cy - 32, 64, 64)), False)
            x, y = cx + axes[side + "x"] * 14, cy + axes[side + "y"] * 14
            moved = any(n.startswith(side + "s_") for n in active)
            self.shape(NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(x - 18, y - 18, 36, 36)), moved or click in active)


class SettingsWindow(NSObject):
    @objc.python_method
    def setup(self, engine, config, changed):
        self.engine, self.config, self.changed = engine, config, changed
        self.popups, self.names, self.sticks, self.lit = {}, {}, {}, set()
        self.capturing = None

        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskMiniaturizable)
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 900, HEIGHT), style, NSBackingStoreBuffered, False)
        self.window.setTitle_("SCUF")
        self.window.setReleasedWhenClosed_(False)
        self.window.center()
        root = FlippedView.alloc().initWithFrame_(NSMakeRect(0, 0, 900, HEIGHT))
        self.window.setContentView_(root)

        self.label(root, "Profil", 20, 20, 50)
        self.profiles = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(66, 15, 220, 26), False)
        self.wire(root, self.profiles, "chooseProfile:")
        actions = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(292, 15, 180, 26), True)
        actions.setAutoenablesItems_(False)
        actions.addItemWithTitle_("Gérer les profils")
        for title, action in PROFILE_ACTIONS:
            if not title:
                actions.menu().addItem_(NSMenuItem.separatorItem())
                continue
            item = actions.menu().addItemWithTitle_action_keyEquivalent_(title, action, "")
            item.setTarget_(self)
            if action == "remove:":
                self.remove = item
        root.addSubview_(actions)

        self.drawing = ControllerView.alloc().initWithFrame_(NSMakeRect(15, 60, 460, 340))
        self.drawing.engine = engine
        root.addSubview_(self.drawing)

        # barre, case de saisie et fleches ; `scale` : valeur affichee / valeur enregistree
        self.numbers = {}
        for i, (key, title, scale, step, unit) in enumerate((
                ("mouse_speed", "Vitesse de la souris", 1, 50, ""),
                ("stick", "Seuil des sticks", 100, 1, "%"),
                ("trigger", "Seuil des gâchettes", 100, 1, "%"))):
            y = 415 + 32 * i
            self.label(root, title, 20, y, 150)
            slider = NSSlider.alloc().initWithFrame_(NSMakeRect(170, y - 3, 190, 24))
            field = NSTextField.alloc().initWithFrame_(NSMakeRect(370, y - 3, 52, 24))
            field.setAlignment_(NSTextAlignmentRight)
            field.cell().setSendsActionOnEndEditing_(True)
            stepper = NSStepper.alloc().initWithFrame_(NSMakeRect(424, y - 3, 19, 26))
            stepper.setIncrement_(step)
            stepper.setValueWraps_(False)
            for control in (slider, stepper):
                control.setMinValue_(LIMITS[key][0] * scale)
                control.setMaxValue_(LIMITS[key][1] * scale)
            for control in (slider, field, stepper):
                self.wire(root, control, "changeNumber:")
            self.label(root, unit, 447, y, 25)
            self.numbers[key] = (scale, slider, field, stepper)

        self.state = self.label(root, "", 20, 525, 455, 60)
        self.state.setTextColor_(NSColor.secondaryLabelColor())
        self.info = [self.label(root, "", 20 + 230 * column, 592, 225, 80) for column in (0, 1)]
        for label in self.info:
            label.setSelectable_(True)  # pour copier le numero de serie
        self.build_rows(root)
        self.reload()
        return self

    @objc.python_method
    def wire(self, parent, control, action):
        control.setTarget_(self)
        control.setAction_(action)
        parent.addSubview_(control)

    @objc.python_method
    def label(self, parent, title, x, y, width, height=18):
        label = NSTextField.wrappingLabelWithString_(title)
        label.setSelectable_(False)
        label.setFrame_(NSMakeRect(x, y, width, height))
        parent.addSubview_(label)
        return label

    @objc.python_method
    def build_rows(self, root):
        height = 16 + sum(40 + 30 * len(rows) + (30 if title in STICKS else 0)
                          for title, rows in SECTIONS)
        rows_view = FlippedView.alloc().initWithFrame_(NSMakeRect(0, 0, 385, height))
        y = 10
        for title, rows in SECTIONS:
            self.label(rows_view, title, 14, y, 300).setFont_(NSFont.boldSystemFontOfSize_(13))
            y += 26
            if title in STICKS:
                self.label(rows_view, "Mode", 30, y + 4, 130)
                popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
                    NSMakeRect(165, y, 205, 26), False)
                popup.addItemsWithTitles_(["4 directions", "Souris"])
                self.wire(rows_view, popup, "chooseMode:")
                self.sticks[STICKS[title]] = popup
                y += 30
            for name, caption in rows:
                self.names[name] = self.label(rows_view, caption, 30, y + 4, 130)
                popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
                    NSMakeRect(165, y, 205, 26), False)
                self.wire(rows_view, popup, "chooseAction:")
                self.popups[name] = popup
                y += 30
            y += 14
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(490, 0, 410, HEIGHT))
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(rows_view)
        root.addSubview_(scroll)

    # ------------------------------------------------------------ affichage

    @objc.python_method
    def reload(self):
        """Affiche le profil courant."""
        self.stop_capture()
        profile = self.config.profile
        self.profiles.removeAllItems()
        self.profiles.addItemsWithTitles_(self.config.names)
        self.profiles.selectItemWithTitle_(self.config.current)
        self.remove.setEnabled_(len(self.config.names) > 1)
        for key in self.numbers:
            self.show_number(key)
        for stick, popup in self.sticks.items():
            popup.selectItemAtIndex_(int(stick in profile["mouse_sticks"]))
        for name in self.popups:
            self.reload_row(name)

    @objc.python_method
    def show_number(self, key):
        scale, *controls = self.numbers[key]
        for control in controls:
            control.setIntegerValue_(round(self.config.profile[key] * scale))

    @objc.python_method
    def reload_row(self, name, title=None):
        popup, profile = self.popups[name], self.config.profile
        action = profile["map"].get(name)
        popup.removeAllItems()
        menu = popup.menu()

        def add(caption, value):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(caption, None, "")
            item.setRepresentedObject_(value)
            menu.addItem_(item)
        add(title or action_label(action), "keep")
        menu.addItem_(NSMenuItem.separatorItem())
        add("Choisir une touche…", "capture")
        for value, caption in ACTIONS:
            add(caption, value)
        add("Aucune", "none")
        popup.selectItemAtIndex_(0)
        popup.setEnabled_(name[:2] not in profile["mouse_sticks"])

    @objc.python_method
    def show(self):
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.window.makeKeyAndOrderFront_(None)

    @objc.python_method
    def refresh(self, message, editing, found):
        """Appele regulierement tant que la fenetre est visible."""
        lines = [f"{name} : {value}" for name, value in found.items()]
        for i, label in enumerate(self.info):
            shown = "\n".join(lines[4 * i:4 * i + 4])
            if label.stringValue() != shown:
                label.setStringValue_(shown)
        self.drawing.setNeedsDisplay_(True)
        active = set(self.engine.active)
        for name in active ^ self.lit:
            if name in self.names:
                self.names[name].setTextColor_(
                    NSColor.controlAccentColor() if name in active else NSColor.labelColor())
        self.lit = active
        if editing:
            message += "\nRien n'est envoyé tant que SCUF est au premier plan."
        if self.state.stringValue() != message:
            self.state.setStringValue_(message)

    # -------------------------------------------------------------- actions

    @objc.python_method
    def save(self):
        self.config.save()
        self.changed()

    @objc.python_method
    def assign(self, name, action):
        if action:
            self.config.profile["map"][name] = action
        else:
            self.config.profile["map"].pop(name, None)
        self.save()
        self.reload_row(name)

    def chooseAction_(self, sender):
        name = next(n for n, popup in self.popups.items() if popup is sender)
        value = sender.selectedItem().representedObject()
        self.stop_capture()
        if value == "capture":
            self.start_capture(name)
        elif value == "keep":
            self.reload_row(name)
        else:
            self.assign(name, None if value == "none" else value)

    @objc.python_method
    def start_capture(self, name):
        self.reload_row(name, "Appuyez sur une touche…")
        monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
            NSEventMaskKeyDown | NSEventMaskFlagsChanged, self.captured)
        self.capturing = (name, monitor)

    @objc.python_method
    def stop_capture(self):
        if self.capturing:
            name, monitor = self.capturing
            self.capturing = None
            NSEvent.removeMonitor_(monitor)
            self.reload_row(name)

    @objc.python_method
    def captured(self, event):
        # Maj, Ctrl... : on ne garde que l'appui, pas le relachement.
        if (self.capturing and (event.type() == NSEventTypeKeyDown or event.modifierFlags()
                                & NSEventModifierFlagDeviceIndependentFlagsMask)):
            name = self.capturing[0]
            self.stop_capture()
            self.assign(name, f"key:{event.keyCode()}")
        return None

    def chooseMode_(self, sender):
        self.config.profile["mouse_sticks"] = [
            stick for stick, popup in self.sticks.items() if popup.indexOfSelectedItem() == 1]
        self.save()
        self.reload()

    def changeNumber_(self, sender):
        key, scale = next((k, n[0]) for k, n in self.numbers.items() if sender in n[1:])
        low, high = LIMITS[key]
        # "1 400", "50 %" ou "50,5" sont acceptes ; un texte invalide est ignore.
        typed = "".join(c for c in sender.stringValue().replace(",", ".")
                        if c not in " %\u00a0\u202f")
        try:
            value = round(float(typed)) / scale
        except (ValueError, OverflowError):
            value = self.config.profile[key]
        value = min(high, max(low, value))
        if value != self.config.profile[key]:
            self.config.profile[key] = value
            self.save()
        self.show_number(key)

    def chooseProfile_(self, sender):
        self.config.select(sender.titleOfSelectedItem())
        self.changed()
        self.reload()

    @objc.python_method
    def profiles_changed(self):
        self.changed()
        self.reload()

    @objc.python_method
    def ask_name(self, title, detail, name, confirm):
        """Demande un nom ; None si annule."""
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(detail)
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(name)
        alert.setAccessoryView_(field)
        alert.addButtonWithTitle_(confirm)
        alert.addButtonWithTitle_("Annuler")
        alert.window().setInitialFirstResponder_(field)
        return field.stringValue() if alert.runModal() == NSAlertFirstButtonReturn else None

    @objc.python_method
    def failed(self, title, error):
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(str(error))
        alert.runModal()

    def create_(self, _):
        name = self.ask_name("Nouveau profil", "Il est vide : aucune action n'est attribuée.",
                             "Mon profil", "Créer")
        if name is not None:
            self.config.create(name)
            self.profiles_changed()

    def duplicate_(self, _):
        name = self.ask_name("Dupliquer le profil", "La copie reprend tous ses réglages.",
                             self.config.current, "Dupliquer")
        if name is not None:
            self.config.duplicate(name)
            self.profiles_changed()

    def rename_(self, _):
        name = self.ask_name("Renommer le profil", "", self.config.current, "Renommer")
        if name is not None:
            self.config.rename(name)
            self.profiles_changed()

    def remove_(self, _):
        alert = NSAlert.alloc().init()
        alert.setMessageText_(f"Supprimer le profil « {self.config.current} » ?")
        alert.addButtonWithTitle_("Supprimer")
        alert.addButtonWithTitle_("Annuler")
        if alert.runModal() == NSAlertFirstButtonReturn:
            self.config.delete()
            self.profiles_changed()

    def exportProfile_(self, _):
        panel = NSSavePanel.savePanel()
        panel.setAllowedFileTypes_(["json"])
        panel.setNameFieldStringValue_(
            self.config.current.replace("/", "-").replace(":", "-") + ".json")
        if panel.runModal() == NSModalResponseOK:
            try:
                self.config.export_to(panel.URL().path())
            except OSError as error:
                self.failed("Export impossible", error)

    def importProfile_(self, _):
        panel = NSOpenPanel.openPanel()
        panel.setAllowedFileTypes_(["json"])
        panel.setAllowsMultipleSelection_(True)
        if panel.runModal() == NSModalResponseOK:
            for url in panel.URLs():
                self.import_file(url.path())

    @objc.python_method
    def import_file(self, path):
        try:
            self.config.import_from(path)
        except (OSError, ValueError) as error:
            self.failed(f"Import impossible : {path.rsplit('/', 1)[-1]}", error)
        self.profiles_changed()
