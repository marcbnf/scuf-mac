"""SCUF : barre des menus et fenetre de reglages.

    SCUF --test     affiche les entrees de la manette
    SCUF --update   installe la derniere version
"""
import signal
import sys
import threading

import objc
from AppKit import (NSAlert, NSAlertFirstButtonReturn, NSApplication, NSApplicationActivationPolicyAccessory, NSMenu,
                    NSMenuItem, NSStatusBar, NSVariableStatusItemLength, NSWorkspace)
from Foundation import (NSURL, NSActivityLatencyCritical, NSBundle, NSObject,
                        NSActivityUserInitiatedAllowingIdleSystemSleep,
                        NSProcessInfo, NSRunLoop, NSRunLoopCommonModes, NSTimer)

import info
import notify
import scuf
import updater
from config import Config
from window import SettingsWindow

SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
CHECK_EVERY = 24 * 3600 * 30  # une fois par jour, en trentiemes de seconde


def current_version():
    """Version de l'app, ou None si elle est lancee depuis les sources."""
    if getattr(sys, "frozen", False):
        return NSBundle.mainBundle().objectForInfoDictionaryKey_("CFBundleShortVersionString")
    return None


class App(NSObject):
    def applicationDidFinishLaunching_(self, _):
        # Sans cela, macOS ralentit les apps en arriere-plan (App Nap).
        self.activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical,
            "Lecture de la manette")
        self.config = Config()
        self.engine = scuf.Engine(self.config.profile, scuf.Output())
        self.reader = info.Reader(self.engine)
        self.low = info.LowBattery()
        self.settings = SettingsWindow.alloc().init().setup(
            self.engine, self.config, self.changed)

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self.version = current_version()
        self.can_notify = bool(self.version) and notify.setup()  # exige une vraie app
        self.add(menu, f"SCUF {self.version or 'dev'}", None).setEnabled_(False)
        self.state = self.add(menu, "", None)
        self.state.setEnabled_(False)
        self.battery = self.add(menu, "", None)
        self.battery.setEnabled_(False)
        self.allow = self.add(menu, "Autoriser SCUF dans les Réglages…", "openPrivacy:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.add(menu, "Régler la manette…", "openSettings:")
        self.profiles = NSMenu.alloc().init()
        self.add(menu, "Profil", None).setSubmenu_(self.profiles)
        self.enabled = self.add(menu, "Active", "toggle:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.update_item = self.add(menu, "", "update:")
        self.update = None       # version disponible
        self.updating = ""       # etape en cours
        self.update_result = None  # depose par le fil de mise a jour, lu par tick_
        self.add(menu, "Quitter", "quit:")
        self.item.setMenu_(menu)

        # Sans menu Edition, Cmd+C, Cmd+V et Cmd+A ne marchent pas dans les champs.
        edit = NSMenu.alloc().initWithTitle_("Édition")
        for title, action, key in (("Couper", "cut:", "x"), ("Copier", "copy:", "c"),
                                   ("Coller", "paste:", "v"),
                                   ("Tout sélectionner", "selectAll:", "a")):
            edit.addItemWithTitle_action_keyEquivalent_(title, action, key)
        bar = NSMenu.alloc().init()
        bar.addItem_(NSMenuItem.alloc().init())  # menu de l'app
        bar.addItemWithTitle_action_keyEquivalent_("Édition", None, "").setSubmenu_(edit)
        NSApplication.sharedApplication().setMainMenu_(bar)

        self.ticks = 0
        self.changed()
        self.tick_(None)
        self.engine.start()
        self.reader.start()
        timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 30, self, "tick:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)
        if self.config.first_launch:
            self.config.save()
            self.settings.show()
        if updater.FAILED in sys.argv[1:]:
            self.update_failed("macOS a refusé de remplacer l'app. Vérifiez SCUF dans "
                               "Confidentialité et sécurité > Gestion des apps.")

    @objc.python_method
    def add(self, menu, title, action):
        item = menu.addItemWithTitle_action_keyEquivalent_(title, action, "")
        item.setTarget_(self)
        return item

    @objc.python_method
    def changed(self):
        """Le profil courant ou la liste des profils a change."""
        self.engine.profile = self.config.profile
        self.profiles.removeAllItems()
        for name in self.config.names:
            self.add(self.profiles, name, "chooseProfile:").setState_(
                name == self.config.current)

    def tick_(self, _):
        # Pas d'envoi quand on regle : les touches iraient dans notre fenetre.
        # Vaut aussi pour les boites de dialogue (nom, import, export).
        app = NSApplication.sharedApplication()
        editing = app.isActive() and app.keyWindow() is not None
        if self.ticks % 30 == 0:
            self.trusted = scuf.trusted()
            engine = self.engine
            self.allow.setHidden_(self.trusted)
            self.message = engine.status
            if not self.trusted:
                self.message += "\nAutorisation requise pour envoyer clavier et souris."
            self.state.setTitle_(self.message.split("\n")[0] if self.trusted
                                 else "Autorisation requise")
            battery = self.reader.found.get("Batterie")
            self.battery.setTitle_(f"Batterie : {battery}")
            self.battery.setHidden_(not battery)
            if self.low.update(self.reader.battery) and self.can_notify:
                notify.send("Batterie de la manette faible",
                            f"Il reste {self.reader.battery[0]:.0f} %. Pensez à la recharger.")
            self.enabled.setState_(engine.enabled)
            ready = self.trusted and engine.connected
            self.item.button().setTitle_(
                "🎮" + ("" if ready else " ⚠︎") +
                (" 🪫" if ready and self.low.low else "") + (" ↑" if self.update else ""))
        if self.version and self.ticks % CHECK_EVERY == 150:  # 5 s apres le lancement
            self.look_for_update(manual=False)
        self.refresh_update()
        self.engine.sending = self.trusted and not editing
        if self.settings.window.isVisible():
            self.settings.refresh(self.message, editing, self.reader.found)
        self.ticks += 1

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _, __):
        self.settings.show()
        return True

    def openSettings_(self, _):
        self.settings.show()

    def openPrivacy_(self, _):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(SETTINGS))

    def chooseProfile_(self, sender):
        self.config.select(sender.title())
        self.changed()
        self.settings.reload()

    def toggle_(self, _):
        self.engine.enabled = not self.engine.enabled
        self.enabled.setState_(self.engine.enabled)

    # --------------------------------------------------------- mise a jour

    @objc.python_method
    def in_background(self, step, work, done):
        """Lance work() hors du fil principal, puis done(resultat, erreur) dans tick_."""
        self.updating = step

        def target():
            try:
                self.update_result = (done, work(), None)
            except Exception as error:
                self.update_result = (done, None, error)
        threading.Thread(target=target, daemon=True).start()

    @objc.python_method
    def refresh_update(self):
        if self.update_result:
            (done, result, error), self.update_result = self.update_result, None
            self.updating = ""
            done(result, error)
        title = self.updating or (f"Installer SCUF {self.update['version']} et relancer"
                                  if self.update else "Rechercher une mise à jour")
        if self.update_item.title() != title:
            self.update_item.setTitle_(title)
        self.update_item.setEnabled_(not self.updating)

    @objc.python_method
    def look_for_update(self, manual):
        if self.updating:
            return

        def done(found, error):
            if not error:
                self.update = found
            if manual and error:
                self.update_failed(error)
            elif manual and not found:
                self.alert("SCUF est à jour", f"Version {self.version}.")
            elif manual:
                self.update_(None)
        self.in_background("Recherche d'une mise à jour…",
                           lambda: updater.check(self.version), done)

    def update_(self, _):
        if self.updating:
            return
        if not self.version:
            return self.alert("Mise à jour impossible", "SCUF est lancée depuis les sources.")
        if not self.update:
            return self.look_for_update(manual=True)
        update, app = self.update, updater.installed_app(sys.executable)
        if not app:
            return self.update_failed("Placez d'abord SCUF dans le dossier Applications.")
        if not self.alert(f"Installer SCUF {update['version']} ?",
                          "SCUF va se fermer puis se relancer. Vos réglages sont conservés.",
                          "Installer", "Annuler"):
            return

        def done(_, error):
            if error:
                self.update_failed(error)
            else:
                NSApplication.sharedApplication().terminate_(None)
        self.in_background(f"Téléchargement de SCUF {update['version']}…",
                           lambda: updater.install(update, app), done)

    @objc.python_method
    def update_failed(self, error):
        if self.alert("Mise à jour impossible", str(error), "Ouvrir GitHub", "Fermer"):
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(updater.PAGE))

    @objc.python_method
    def alert(self, title, detail, *buttons):
        """Vrai si le premier bouton est choisi."""
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(detail)
        for button in buttons:
            alert.addButtonWithTitle_(button)
        return alert.runModal() == NSAlertFirstButtonReturn

    def quit_(self, _):
        NSApplication.sharedApplication().terminate_(None)

    def applicationWillTerminate_(self, _):
        self.engine.stop()
        self.engine.join(2)  # laisse le temps de relacher les touches


def update_from_terminal():
    version = current_version()
    app = version and updater.installed_app(sys.executable)
    if not app:
        sys.exit("SCUF doit être dans un dossier modifiable, comme Applications.")
    try:
        update = updater.check(version)
        if not update:
            return print(f"SCUF {version} est à jour.")
        print(f"Installation de SCUF {update['version']}...", flush=True)
        updater.install(update, app)
    except updater.UpdateError as error:
        sys.exit(f"Mise à jour impossible : {error}")


def main():
    if "--test" in sys.argv[1:]:
        return scuf.test()
    if "--update" in sys.argv[1:]:
        return update_from_terminal()
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = App.alloc().init()
    app.setDelegate_(delegate)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: app.terminate_(None))
    app.run()


if __name__ == "__main__":
    main()
