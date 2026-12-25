"""SCUF dans la barre des menus. `SCUF --test` affiche les boutons dans le Terminal."""
import signal
import sys
import threading

import objc
from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSMenu,
                    NSMenuItem, NSStatusBar, NSVariableStatusItemLength, NSWorkspace)
from Foundation import (NSURL, NSActivityLatencyCritical, NSBundle, NSObject,
                        NSActivityUserInitiatedAllowingIdleSystemSleep,
                        NSProcessInfo, NSRunLoop, NSRunLoopCommonModes, NSTimer)

import scuf

SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"


class App(NSObject):
    def applicationDidFinishLaunching_(self, _):
        self.stop = threading.Event()
        self.worker = None
        self.message = ""
        # Sans cela, macOS ralentit les apps en arriere-plan (App Nap).
        self.activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical,
            "Lecture de la manette")

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        version = NSBundle.mainBundle().objectForInfoDictionaryKey_(
            "CFBundleShortVersionString") or "dev"
        self.add(menu, f"SCUF {version}", None).setEnabled_(False)
        self.state = self.add(menu, "", None)
        self.state.setEnabled_(False)
        self.settings = self.add(menu, "Autoriser SCUF dans les Réglages…", "openSettings:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.add(menu, "Quitter", "quit:")
        self.item.setMenu_(menu)

        self.refresh_(None)
        # Suit l'etat de la manette et detecte l'autorisation des qu'elle est donnee.
        timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1, self, "refresh:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)

    @objc.python_method
    def add(self, menu, title, action):
        item = menu.addItemWithTitle_action_keyEquivalent_(title, action, "")
        item.setTarget_(self)
        return item

    @objc.python_method
    def work(self):
        try:
            scuf.run(self.stop, status=self.set_message)
        except Exception as error:
            self.message = f"Erreur : {error}"

    @objc.python_method
    def set_message(self, message):
        self.message = message  # affiche par refresh_, sur le fil principal

    def refresh_(self, _):
        allowed = scuf.trusted()
        if allowed and self.worker is None:
            self.worker = threading.Thread(target=self.work, daemon=True)
            self.worker.start()
        self.settings.setHidden_(allowed)
        self.state.setTitle_(self.message if allowed else "Autorisation requise")
        ready = allowed and self.message == "Manette connectee"
        self.item.button().setTitle_("🎮" if ready else "🎮 ⚠︎")

    def openSettings_(self, _):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(SETTINGS))

    def quit_(self, _):
        NSApplication.sharedApplication().terminate_(None)

    def applicationWillTerminate_(self, _):
        self.stop.set()
        if self.worker:
            self.worker.join(2)  # laisse le temps de relacher les touches


def main():
    if "--test" in sys.argv[1:]:
        return scuf.main()
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = App.alloc().init()
    app.setDelegate_(delegate)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: app.terminate_(None))
    app.run()


if __name__ == "__main__":
    main()
