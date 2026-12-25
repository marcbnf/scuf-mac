"""python -m unittest : moteur et profils, sans manette ni autorisation."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import info
import scuf
import updater
from config import Config, defaults, new_profile


def report(buttons=0, extra=0, hat=8, ls=(0, 0), rs=(0, 0), rt=0):
    data = [6] + [b for v in (*ls, *rs) for b in v.to_bytes(2, "little", signed=True)]
    return data + [0, (rt & 0x3F) << 2, hat << 4 | rt >> 6, buttons, 0, extra, 0]


class Recorder:
    def __init__(self):
        self.log, self.moved = [], [0, 0]

    def press(self, action, down):
        self.log.append((action, down))

    def scroll(self, direction):
        self.log.append(("tick", direction))

    def move(self, dx, dy):
        self.moved[0] += dx
        self.moved[1] += dy


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.out = Recorder()
        self.engine = scuf.Engine(new_profile(), self.out)
        self.engine.sending = True

    def play(self, now=1.0, **state):
        self.engine.feed(report(**state))
        return self.engine.emit(now)

    def test_decode(self):
        _, axes = scuf.decode(report(rt=1023, ls=(-32768, 32767)))
        self.assertEqual((axes["rt"], axes["lt"], axes["lx"], axes["ly"]), (1, 0, -1, 1))
        self.assertEqual(scuf.decode(report(hat=1))[0], {"dpad_up", "dpad_right"})
        self.assertIsNone(scuf.decode([1] * 16))

    def test_press_release(self):
        self.play(buttons=1)
        self.play(buttons=1)
        self.play()
        self.assertEqual(self.out.log, [("key:49", True), ("key:49", False)])

    def test_paddle_hides_its_echo(self):
        self.play(buttons=1, extra=1 << 3)
        self.assertEqual(self.out.log, [("key:5", True)])

    def test_not_sending_releases(self):
        self.play(buttons=1)
        self.engine.sending = False
        self.play(buttons=1)
        self.assertEqual(self.out.log[-1], ("key:49", False))
        self.assertEqual(self.engine.active, {"a"})  # toujours visible dans la fenetre

    def test_mouse_stick(self):
        self.engine.profile = new_profile(mouse_sticks=["rs"])
        for i in range(101):
            busy = self.play(now=1 + i / 100, rs=(32767, 0))
        self.assertTrue(busy)
        self.assertEqual(self.out.log, [])  # pas de fleches en plus
        self.assertAlmostEqual(self.out.moved[0], 1400, delta=30)
        self.assertEqual(self.out.moved[1], 0)

    def test_scroll_repeats(self):
        self.engine.profile = new_profile({"a": "scroll:up"})
        for i in range(3):
            self.play(now=1 + i / 10, buttons=1)
        self.assertEqual(self.out.log.count(("tick", "up")), 3)

    def test_unplug_and_quit_release_keys(self):
        reads = []

        class Device:
            def read(self, *_):
                time.sleep(0.005)
                reads.append(1)
                if len(reads) == 5:  # debranchee une seule fois
                    raise OSError
                return report(buttons=1)

            def close(self):
                pass
        with mock.patch.object(scuf, "open_controller", lambda: (Device(), scuf.CABLE)):
            self.engine.start()
            limit = time.monotonic() + 20
            while len(self.out.log) < 3 and time.monotonic() < limit:
                time.sleep(0.01)  # jusqu'a l'appui qui suit la reconnexion
            self.engine.stop()
            self.engine.join(5)
        self.assertFalse(self.engine.is_alive())
        self.assertEqual(self.out.log, [("key:49", True), ("key:49", False)] * 2)

    def test_wireless_silence_releases_keys(self):
        class Receiver:
            start = time.monotonic()

            def read(self, *_):
                time.sleep(0.005)
                return report(buttons=1) if time.monotonic() - self.start < 0.1 else []

            def close(self):
                pass
        with mock.patch.object(scuf, "open_controller", lambda: (Receiver(), scuf.RECEIVER)), \
                mock.patch.object(scuf, "SILENCE", 0.05):
            self.engine.start()
            limit = time.monotonic() + 20
            while len(self.out.log) < 2 and time.monotonic() < limit:
                time.sleep(0.01)
            time.sleep(0.1)
            self.assertFalse(self.engine.connected)
            self.assertEqual(self.engine.status, scuf.OFF)
            self.engine.stop()
            self.engine.join(5)
        self.assertEqual(self.out.log, [("key:49", True), ("key:49", False)])

    def test_receiver_without_controller(self):
        for alone, found in ((True, True), (False, False)):
            engine = scuf.Engine(new_profile(), self.out)
            with mock.patch.object(scuf, "open_controller", lambda: (None, None)), \
                    mock.patch.object(scuf, "receiver_alone", lambda: alone):
                engine.start()
                limit = time.monotonic() + 20
                while not engine.status and time.monotonic() < limit:
                    time.sleep(0.01)
                engine.stop()
                engine.join(5)
            self.assertEqual(engine.status == scuf.OFF, found)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"

    def test_saved_and_reloaded(self):
        config = Config(self.path)
        config.duplicate("Course")
        config.profile["map"]["a"] = "key:0"
        config.save()
        again = Config(self.path)
        self.assertEqual((again.current, again.profile["map"]["a"]), ("Course", "key:0"))
        self.assertNotEqual(again.data["profiles"]["Jeu clavier"]["map"]["a"], "key:0")
        again.delete()
        self.assertNotIn("Course", again.names)

    def test_create_and_rename(self):
        config = Config(self.path)
        first = config.names[0]
        config.rename("  Course   auto ")
        self.assertEqual((config.names[0], config.current), ("Course auto",) * 2)
        self.assertNotIn(first, config.names)
        config.rename("Jeu clavier")  # deja pris : l'autre profil n'est pas ecrase
        self.assertEqual(config.current, "Jeu clavier 2")
        self.assertEqual(len(config.names), 3)
        config.rename("   ")
        self.assertEqual(config.current, "Jeu clavier 2")
        config.create("Vide")
        self.assertEqual(Config(self.path).profile["map"], {})

    def test_export_import(self):
        config = Config(self.path)
        config.profile["mouse_speed"] = 900
        file = self.path.with_name("export.json")
        config.export_to(file)
        config.import_from(file)
        self.assertEqual(config.current, "Jeu clavier + souris 2")
        self.assertEqual(config.profile, config.data["profiles"]["Jeu clavier + souris"])

    def test_bad_import_changes_nothing(self):
        config = Config(self.path)
        good = {"scuf_profile": 1, "name": "x", "profile": new_profile()}
        file = self.path.with_name("bad.json")
        for bad in ("{oups", "[]", "{}", json.dumps(good | {"profile": None}),
                    json.dumps(good | {"profile": new_profile({"a": "shell:rm"})}),
                    json.dumps(good | {"profile": new_profile({"zz": "key:1"})}),
                    json.dumps(good | {"profile": new_profile({"a": ["key:1"]})}),
                    json.dumps(good | {"profile": new_profile() | {"stick": "0.5"}}),
                    json.dumps(good | {"profile": new_profile() | {"mouse_speed": 1e9}})):
            file.write_text(bad)
            with self.assertRaises(ValueError, msg=bad):
                config.import_from(file)
        self.assertEqual(config.data, defaults())

    def test_unreadable_file_is_kept(self):
        self.path.write_text("{oups")
        self.assertEqual(Config(self.path).data, defaults())
        self.assertEqual(self.path.with_suffix(".illisible.json").read_text(), "{oups")


class InfoTest(unittest.TestCase):
    def read(self, answers, usage=0xFF42, product=scuf.CABLE):
        sent = []

        class Device:
            def open_path(self, _):
                pass

            def write(self, data):
                sent.append(bytes(data))
                self.queue = [[3, 0, 1] + [0] * 61]  # une notification passe avant
                if data[3] in answers:
                    self.queue.append([1, data[1] - 8, 2, *answers[data[3]]] + [0] * 57)

            def read(self, *_):
                return self.queue.pop(0) if self.queue else []

            def close(self):
                sent.append("closed")
        interface = {"path": b"x", "usage_page": usage, "usage": 1, "vendor_id": 0x2E95,
                     "product_id": 0x434D, "product_string": "SCUF", "serial_number": "",
                     "manufacturer_string": "Scuf Gaming"}
        with mock.patch.object(info.hid, "enumerate", return_value=[interface]), \
                mock.patch.object(info.hid, "device", Device):
            return *info.read(product), sent

    def test_answers(self):
        found, battery, sent = self.read(
            {0x0F: [0, 0xCA, 3], 0x10: [0, 1], 0x13: [0, 0, 0x0E, 0x3E]})
        self.assertEqual(battery, (97, True))
        self.assertEqual(found["Batterie"], "97 %, en charge")
        self.assertEqual(found["Version interne"], "0.14.62")
        self.assertEqual(found["N° de série"], "non fourni")
        self.assertEqual(sent.pop(), "closed")
        self.assertEqual({s[:3] for s in sent}, {b"\x02\x08\x02"})  # uniquement des lectures

    def test_errors_and_nonsense_are_hidden(self):
        found, battery, _ = self.read({0x0F: [5, 0x52, 3], 0x10: [0, 1]})
        self.assertNotIn("Batterie", found)
        self.assertIsNone(battery)
        self.assertNotIn("Batterie", self.read({0x0F: [0, 0xFF, 0xFF]})[0])
        self.assertEqual(len(self.read({}, usage=0x0C)[0]), 5)

    def test_wireless_asks_the_controller_not_the_receiver(self):
        found, battery, sent = self.read({0x0F: [0, 0x64, 0], 0x10: [0, 2]}, product=scuf.RECEIVER)
        self.assertEqual((found["Batterie"], battery), ("10 %, sur batterie", (10, False)))
        self.assertEqual({s[:3] for s in sent[:-1]}, {b"\x02\x09\x02"})

    def test_low_battery_warns_once_per_discharge(self):
        low = info.LowBattery()
        told = [low.update(b) for b in ((50, False), (15, False), (14.9, False), (14, False),
                                        None, (16, False), (14, False))]
        self.assertEqual(told, [False, False, True, False, False, False, False])
        self.assertTrue(low.low)
        self.assertFalse(low.update((14, True)))  # mise en charge
        self.assertFalse(low.low)
        self.assertTrue(low.update((14, False)))


class UpdaterTest(unittest.TestCase):
    def latest(self, tag, current="1.9.0"):
        name = f"SCUF-{tag[1:]}.dmg"
        release = {"tag_name": tag, "assets": [{"name": name, "id": 7, "digest": "sha256:x"}]}
        with mock.patch.object(updater, "fetch", return_value=json.dumps(release)):
            return updater.check(current)

    def test_only_newer_versions(self):
        self.assertEqual(self.latest("v1.10.0")["version"], "1.10.0")
        self.assertIsNone(self.latest("v1.9.0"))
        self.assertIsNone(self.latest("v1.8.9"))
        with self.assertRaises(updater.UpdateError):
            self.latest("v2.0.0/../x")

    def test_bad_answer(self):
        for answer in ("", "[]", "{}", '{"tag_name": "v9.0.0", "assets": []}'):
            with mock.patch.object(updater, "fetch", return_value=answer), \
                    self.assertRaises(updater.UpdateError):
                updater.check("1.0.0")

    def test_same_certificate_as_build(self):
        self.assertIn(f'CERTIFICATE="{updater.CERTIFICATE}"',
                      Path(__file__).with_name("build.sh").read_text())

    def swap(self, work_exists=True):
        with tempfile.TemporaryDirectory() as folder:
            app, work = Path(folder, "SCUF.app"), Path(folder, "work")
            app.mkdir()
            (app / "old").touch()
            work.mkdir()
            if work_exists:
                (work / "SCUF.app").mkdir()
                (work / "SCUF.app/new").touch()
            script = "open() { :; }\n" + updater.SWAP
            subprocess.run(["/bin/sh", "-c", script, "x", "99999999", app, work / "SCUF.app",
                            work], stderr=subprocess.DEVNULL)
            return sorted(p.name for p in app.iterdir()), work.exists()

    def test_swap_and_rollback(self):
        self.assertEqual(self.swap(), (["new"], False))
        self.assertEqual(self.swap(work_exists=False), (["old"], False))


if __name__ == "__main__":
    unittest.main()
