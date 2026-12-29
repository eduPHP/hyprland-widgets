"""hyprkeys/binds.py: which shortcuts the empty-desktop card shows."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hyprkeys"))
import binds  # noqa: E402


def b(mods, key, dispatcher, arg="", code=0):
    return {"modmask": mods, "key": key, "keycode": code, "dispatcher": dispatcher, "arg": arg, "submap": ""}


class Rows(unittest.TestCase):
    def rows(self, *items):
        return {r.text: r for _s, rows in binds.rows(list(items)) for r in rows}

    def test_only_what_is_bound(self):
        self.assertEqual(self.rows(), {})
        got = self.rows(b(64, "SPACE", "exec", "hyprmenu"), b(72, "SPACE", "exec", "hyprmenu menu"))
        self.assertEqual(list(got), ["start menu"])
        self.assertEqual(got["start menu"].keys, ("super", "space"))
        self.assertEqual(got["start menu"].run, "hyprmenu")

    def test_the_super_key_wins_over_a_shorter_bind(self):
        got = self.rows(b(0, "F1", "workspace", "1"), b(64, "", "workspace", "1", 10), b(64, "", "workspace", "9", 18))
        self.assertEqual(got["go to workspace"].keys, ("super", "1 – 9"))
        self.assertIsNone(got["go to workspace"].run)

    def test_arrows_fold(self):
        got = self.rows(b(64, "left", "movefocus", "l"), b(64, "right", "movefocus", "r"))
        self.assertEqual(got["move focus"].keys, ("super", "←↑↓→"))

    def test_browser_through_xdg(self):
        got = self.rows(b(65, "B", "exec", 'gtk-launch "$(xdg-settings get default-web-browser)"'))
        self.assertEqual(got["browser"].keys, ("super", "shift", "b"))


class Empty(unittest.TestCase):
    MON = [{"name": "A", "focused": False, "activeWorkspace": {"id": 1, "name": "1"}},
           {"name": "B", "focused": True, "activeWorkspace": {"id": 2, "name": "2"}, "specialWorkspace": {"name": ""}}]

    def test_focused_monitor_decides(self):
        self.assertEqual(binds.empty_monitor(self.MON, [{"id": 1, "windows": 3}, {"id": 2, "windows": 0}]), ("B", "2"))
        self.assertIsNone(binds.empty_monitor(self.MON, [{"id": 2, "windows": 1}]))

    def test_scratchpad_on_top(self):
        mon = [{**self.MON[1], "specialWorkspace": {"name": "special:scratchpad"}}]
        self.assertIsNone(binds.empty_monitor(mon, []))


if __name__ == "__main__":
    unittest.main()
