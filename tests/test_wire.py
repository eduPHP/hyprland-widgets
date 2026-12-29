"""installer/wire.py: the edits it makes to configs that people already have."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "installer"))
import wire  # noqa: E402

BAR = """// my bar
{
  "layer": "top", // keep me
  "modules-left": ["hyprland/workspaces"],
  "modules-center": ["clock"],
  /* right */
  "modules-right": ["pulseaudio#a", "network", "battery", "tray",],
  "clock": { "format": "{:%H:%M} // not a comment" },
}
"""


class Waybar(unittest.TestCase):
    def test_stock_modules_give_their_place(self):
        text, replaced = wire.bar_modules(BAR, {})
        bar = wire.loads(text)
        self.assertEqual(bar["modules-center"], ["custom/hyprcal", "custom/hyprbell"])
        self.assertEqual(bar["modules-right"], ["custom/mic", "custom/sound", "custom/wifi", "battery", "tray"])
        self.assertEqual(bar["include"], [wire.INCLUDE])
        self.assertIn("// keep me", text)
        self.assertEqual(bar["clock"]["format"], "{:%H:%M} // not a comment")
        self.assertEqual(set(replaced), {"clock", "network", "pulseaudio#a"})

    def test_twice_changes_nothing(self):
        once, replaced = wire.bar_modules(BAR, {})
        self.assertEqual(wire.bar_modules(once, replaced), (once, replaced))

    def test_remove_puts_the_stock_modules_back(self):
        text, replaced = wire.bar_modules(BAR, {})
        back = wire.loads(wire.unwire_bar(text, replaced))
        before = wire.loads(BAR)
        for k in wire.LISTS:
            self.assertEqual(back[k], before[k])
        self.assertEqual(back["include"], [])

    def test_no_stock_modules_and_no_lists(self):
        bar = wire.loads(wire.bar_modules('{"layer": "top"}', {})[0])
        self.assertEqual(bar["modules-right"], ["custom/wifi", "custom/mic", "custom/sound"])

    def test_wired_by_hand_is_left_alone(self):
        mine = '{"modules-right": ["group/x"], "group/x": {"modules": ["custom/wifi", "custom/mic", "custom/sound"]},' \
               ' "modules-center": ["custom/hyprcal", "custom/hyprbell"]}'
        self.assertEqual(wire.bar_modules(mine, {}), (mine, {}))
        self.assertEqual(wire.unwire_bar(mine, {}), mine)

    def test_list_of_bars_and_existing_include(self):
        bar = wire.loads(wire.bar_modules('[{"include": "a.json", "modules-left": []}, {"name": "b"}]', {})[0])
        self.assertEqual(bar[0]["include"], ["a.json", wire.INCLUDE])
        self.assertEqual(bar[1], {"name": "b"})


class Hyprland(unittest.TestCase):
    def conf(self, text, **files):
        d = Path(tempfile.mkdtemp())
        for name, body in files.items():
            (d / f"{name}.conf").write_text(body)
        (d / "hyprland.conf").write_text(text)
        return wire.hypr_conf(wire.hypr_lines(d / "hyprland.conf", d / "ours.conf"))

    def test_empty_config_gets_everything(self):
        text, notes = self.conf("")
        for d in wire.DAEMONS:
            self.assertIn(f"exec-once = {d}\n", text)
        self.assertEqual(text.count("\nbind"), len(wire.BINDS))
        self.assertEqual(notes, [])

    def test_a_taken_key_is_kept(self):
        text, notes = self.conf("$mainMod = SUPER\nbind = $mainMod, space, exec, wofi --show drun # launcher")
        self.assertNotIn("SUPER, SPACE,", text)
        self.assertEqual(len(notes), 1)
        self.assertIn("wofi", notes[0])

    def test_what_is_wired_by_hand_is_not_repeated(self):
        text, notes = self.conf("source = ./a.conf\nenv = PATH,$HOME/.local/bin:$PATH",
                                a="exec-once = ~/.local/bin/hyprbell --daemon\nbindd = SUPER, N, Bell, exec, hyprbell\n"
                                  "exec-once = hyprpaper")
        self.assertNotIn("hyprbell", text)
        self.assertNotIn("env = PATH", text)
        self.assertNotIn("bg-next --restore", text)
        self.assertEqual(notes, [])

    def test_block_comes_and_goes(self):
        for before in ("a = 1\n", "a = 1", "", "a = 1\n\n\n"):
            once = wire.with_block(before, "source = x")
            self.assertEqual(wire.with_block(once, "source = x"), once)
            self.assertEqual(wire.strip_block(once).strip(), before.strip())


if __name__ == "__main__":
    unittest.main()
