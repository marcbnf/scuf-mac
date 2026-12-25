"""SCUF : barre des menus et fenetre de reglages. `SCUF --test` affiche les entrees."""
import signal
import sys

import objc
from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSMenu,
                    NSMenuItem, NSStatusBar, NSVariableStatusItemLength, NSWorkspace)
from Foundation import (NSURL, NSActivityLatencyCritical, NSBundle, NSObject,
                        NSActivityUserInitiatedAllowingIdleSystemSleep,
                        NSProcessInfo, NSRunLoop, NSRunLoopCommonModes, NSTimer)

import scuf
from config import Config
from window import SettingsWindow

SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


class App(NSObject):
    def applicationDidFinishLaunching_(self, _):
        # Sans cela, macOS ralentit les apps en arriere-plan (App Nap).
        self.activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical,
            "Lecture de la manette")
        self.config = Config()
        self.engine = scuf.Engine(self.config.profile, scuf.Output())
        self.settings = SettingsWindow.alloc().init().setup(
            self.engine, self.config, self.changed)

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        version = NSBundle.mainBundle().objectForInfoDictionaryKey_(
            "CFBundleShortVersionString") or "dev"
        self.add(menu, f"SCUF {version}", None).setEnabled_(False)
        self.state = self.add(menu, "", None)
        self.state.setEnabled_(False)
        self.allow = self.add(menu, "Autoriser SCUF dans les Réglages…", "openPrivacy:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.add(menu, "Régler la manette…", "openSettings:")
        self.profiles = NSMenu.alloc().init()
        self.add(menu, "Profil", None).setSubmenu_(self.profiles)
        self.enabled = self.add(menu, "Active", "toggle:")
        menu.addItem_(NSMenuItem.separatorItem())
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
        timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 30, self, "tick:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)
        if self.config.first_launch:
            self.config.save()
            self.settings.show()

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
            self.enabled.setState_(engine.enabled)
            ready = self.trusted and engine.connected
            self.item.button().setTitle_("🎮" if ready else "🎮 ⚠︎")
        self.engine.sending = self.trusted and not editing
        if self.settings.window.isVisible():
            self.settings.refresh(self.message, editing)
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

    def quit_(self, _):
        NSApplication.sharedApplication().terminate_(None)

    def applicationWillTerminate_(self, _):
        self.engine.stop()
        self.engine.join(2)  # laisse le temps de relacher les touches


def main():
    if "--test" in sys.argv[1:]:
        return scuf.test()
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = App.alloc().init()
    app.setDelegate_(delegate)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: app.terminate_(None))
    app.run()


if __name__ == "__main__":
    main()
