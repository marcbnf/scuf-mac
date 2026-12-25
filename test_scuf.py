"""python -m unittest : moteur et profils, sans manette ni autorisation."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import scuf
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
        with mock.patch.object(scuf, "open_controller", Device):
            self.engine.start()
            limit = time.monotonic() + 20
            while len(self.out.log) < 3 and time.monotonic() < limit:
                time.sleep(0.01)  # jusqu'a l'appui qui suit la reconnexion
            self.engine.stop()
            self.engine.join(5)
        self.assertFalse(self.engine.is_alive())
        self.assertEqual(self.out.log, [("key:49", True), ("key:49", False)] * 2)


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

    def test_unreadable_file_is_kept(self):
        self.path.write_text("{oups")
        self.assertEqual(Config(self.path).data, defaults())
        self.assertEqual(self.path.with_suffix(".illisible.json").read_text(), "{oups")


if __name__ == "__main__":
    unittest.main()
