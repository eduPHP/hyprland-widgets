#!/usr/bin/env python3
"""Wire the widgets into Hyprland, waybar and mako. Used by ../install.sh; also runs alone:

    wire.py apply  [--starter] [--keymap br --variant abnt2] [--dry-run]
    wire.py remove [--dry-run]

What it does to a setup that already exists is small and undoable:

  ~/.config/hypr/hyprland-widgets.conf     generated: autostart, keys, theme colours, PATH
  ~/.config/hypr/hyprland.conf             one marked block that sources it
  ~/.config/waybar/hyprland-widgets.jsonc  generated: the modules' definitions (pulled in with "include")
  ~/.config/waybar/hyprland-widgets.css    generated: their style
  ~/.config/waybar/config.jsonc            the include, and the modules in the bar: clock, network and
                                           pulseaudio give their place to hyprcal, wifi and sound
  ~/.config/waybar/style.css, ~/.config/mako/config   one import line on top

Something that is already wired by hand (a daemon in an exec-once, a bind that runs the widget, a
module in the bar) is left alone, and so is a key that already does something else. Every file
that existed gets a .bak.hyprland-widgets.<date> copy before it changes. `--starter` first writes a
whole desktop config from starter/, only the files that don't exist yet.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "hyprland-widgets/wiring.json"
THEME = CONFIG / "omarchy/current/theme"
NAME = "hyprland-widgets"
BEGIN, END = f"# >>> {NAME} (written by its install.sh)", f"# <<< {NAME}"
STAMP = time.strftime("%Y%m%d-%H%M%S")

DAEMONS = ("sound-widget --daemon", "hyprcal --daemon", "hyprpower --daemon", "hyprtheme --daemon",
           "hyprmenu --daemon", "hyprbell --daemon", "hyprkeys --daemon", "qs -c hyprbt -d")
# flags, mods, key, description, command
BINDS = (
    ("d", "SUPER", "SPACE", "Start menu", "hyprmenu"),
    ("d", "SUPER ALT", "SPACE", "Start menu (Omarchy menu)", "hyprmenu menu"),
    ("d", "SUPER CTRL SHIFT", "SPACE", "Pick theme", "hyprtheme"),
    ("d", "SUPER CTRL", "SPACE", "Next background", "omarchy-theme-bg-next"),
    ("d", "SUPER CTRL", "W", "Wifi controls", "wifi-widget"),
    ("d", "SUPER CTRL", "A", "Audio controls", "sound-widget"),
    ("d", "SUPER CTRL", "B", "Bluetooth controls", "qs -c hyprbt ipc call bt toggle"),
    ("d", "SUPER CTRL", "P", "Power and display controls", "hyprpower"),
    ("d", "SUPER CTRL", "N", "Notification history", "hyprbell"),
    ("d", "SUPER ALT", "C", "Calendar (full view)", "hyprcal full"),
    ("eld", "", "XF86AudioRaiseVolume", "Volume up", "sound-widget up"),
    ("eld", "", "XF86AudioLowerVolume", "Volume down", "sound-widget down"),
    ("ld", "", "XF86AudioMute", "Mute", "sound-widget mute"),
    ("ld", "", "XF86AudioMicMute", "Mute microphone", "sound-widget mic-mute"),
)
WALLPAPER_TOOLS = r"omarchy-theme-bg-next|swaybg|hyprpaper|swww|awww|wpaperd|mpvpaper|waypaper"


class Files:
    """Every write goes through here: backup first, nothing when the text is the same."""

    def __init__(self, dry: bool):
        self.dry = dry

    def write(self, path: Path, text: str, backup: bool = True) -> bool:
        old = path.read_text() if path.exists() else None
        if old == text:
            return False
        print(f"  {'would write' if self.dry else 'wrote'} {tilde(path)}")
        if self.dry:
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        if old is not None and backup:
            shutil.copy2(path, path.with_name(f"{path.name}.bak.{NAME}.{STAMP}"))
        path.write_text(text)  # in place, so a symlinked dotfile stays a symlink
        return True

    def delete(self, path: Path) -> None:
        if path.exists():
            print(f"  {'would remove' if self.dry else 'removed'} {tilde(path)}")
            if not self.dry:
                path.unlink()


def tilde(p: Path) -> str:
    return str(p).replace(str(HOME), "~", 1)


# ---------- marked blocks ----------

def strip_block(text: str) -> str:
    return re.sub(rf"\n?^{re.escape(BEGIN)}$.*?^{re.escape(END)}$\n?", "", text, flags=re.M | re.S)


def with_block(text: str, body: str, top: bool = False) -> str:
    text = strip_block(text)
    if top:
        return f"{BEGIN}\n{body}\n{END}\n{text}"
    return text.rstrip("\n") + ("\n\n" if text.strip() else "") + f"{BEGIN}\n{body}\n{END}\n"


# ---------- Hyprland ----------

def hypr_lines(root: Path, skip: Path, seen: set | None = None, variables: dict | None = None) -> list[tuple[str, str]]:
    """(keyword, value) of the whole config, sources followed and $variables filled in."""
    seen = set() if seen is None else seen
    variables = {} if variables is None else variables
    real = root.resolve()
    if real in seen or real == skip.resolve() or not real.is_file():
        return []
    seen.add(real)
    out = []
    for raw in real.read_text(errors="replace").splitlines():
        line = re.split(r"(?<!#)#(?!#)", raw, maxsplit=1)[0].strip()
        key, eq, value = (x.strip() for x in line.partition("="))
        if not eq:
            continue
        for name in sorted(variables, key=len, reverse=True):
            value = value.replace(name, variables[name])
        if key.startswith("$"):
            variables[key] = value
        elif key == "source":
            out.append((key, value))
            for f in sorted(glob.glob(os.path.join(real.parent, os.path.expanduser(os.path.expandvars(value))))):
                out += hypr_lines(Path(f), skip, seen, variables)
        else:
            out.append((key, value))
    return out


def combo(mods: str, key: str) -> tuple[frozenset, str]:
    names = {"WIN": "SUPER", "LOGO": "SUPER", "MOD4": "SUPER", "CONTROL": "CTRL", "MOD1": "ALT"}
    return frozenset(names.get(m, m) for m in re.findall(r"SUPER|WIN|LOGO|MOD4|CTRL|CONTROL|ALT|MOD1|SHIFT", mods.upper())), key.upper()


def hypr_conf(lines: list[tuple[str, str]], theme: Path = THEME, home: Path = HOME) -> tuple[str, list[str]]:
    """The generated file, and a note for every key that was already taken."""
    execs = [v for k, v in lines if k.startswith("exec")]
    taken: dict[tuple, str] = {}
    commands = []
    for k, v in lines:
        if not re.fullmatch(r"bind[a-z]*", k):
            continue
        parts = [p.strip() for p in v.split(",", 4 if "d" in k[4:] else 3)]
        if "d" in k[4:]:
            del parts[2:3]
        if len(parts) >= 3:
            taken[combo(parts[0], parts[1])] = " ".join(p for p in parts[2:] if p)
            commands.append(parts[3] if len(parts) > 3 else "")

    out = [f"# {NAME}: generated by its install.sh, which rewrites it. Put your own changes in your other files."]
    if not any(k == "env" and v.startswith("PATH") and ".local/bin" in v for k, v in lines):
        out += ["# the widgets call each other by name", f"env = PATH,{home}/.local/bin:$PATH"]
    if not any(k == "source" and "omarchy/current/theme" in v for k, v in lines):
        out += ["", "# window borders follow the theme", f"source = {theme}/hyprland.conf"]

    daemons = [d for d in DAEMONS if not any(re.search(rf"(^|[\s/]){re.escape(d)}", e) for e in execs)]
    out += [""] + [f"exec-once = {d}" for d in daemons]
    if not any(re.search(WALLPAPER_TOOLS, e) for e in execs):
        out.append("exec-once = omarchy-theme-bg-next --restore")

    notes = []
    out.append("")
    for flags, mods, key, text, cmd in BINDS:
        # already on a key of yours (sound-widget and hyprtheme also through their wrappers)
        alias = "hyprtheme|omarchy-theme-menu" if cmd == "hyprtheme" else re.escape(cmd)
        if any(re.fullmatch(rf"(\S*/)?({alias})", c) for c in commands):
            continue
        used = taken.get(combo(mods, key))
        if used:
            notes.append(f"{' + '.join([*mods.split(), key])} already does \"{used}\"; kept. To use it for {text.lower()}: {cmd}")
            continue
        out.append(f"bind{flags} = {mods}, {key}, {text}, exec, {cmd}")
    return "\n".join(out) + "\n", notes


def wire_hypr(files: Files) -> None:
    conf, ours = CONFIG / "hypr/hyprland.conf", CONFIG / f"hypr/{NAME}.conf"
    if not conf.exists():
        print("  no ~/.config/hypr/hyprland.conf: nothing wired in Hyprland (run with --starter)")
        return
    text, notes = hypr_conf(hypr_lines(conf, ours))
    files.write(ours, text, backup=False)
    files.write(conf, with_block(conf.read_text(), f"source = {ours}"))
    for n in notes:
        print(f"  note: {n}")


# ---------- JSON with comments, edited in place ----------

def skip_blank(t: str, i: int) -> int:
    while i < len(t):
        if t[i].isspace():
            i += 1
        elif t.startswith("//", i):
            i = t.find("\n", i) if "\n" in t[i:] else len(t)
        elif t.startswith("/*", i):
            i = t.index("*/", i) + 2
        else:
            break
    return i


def value_end(t: str, i: int) -> int:
    if t[i] == '"':
        i += 1
        while t[i] != '"':
            i += 2 if t[i] == "\\" else 1
        return i + 1
    if t[i] in "[{":
        close = "]" if t[i] == "[" else "}"
        i = skip_blank(t, i + 1)
        while t[i] != close:
            i = skip_blank(t, i + 1 if t[i] in ",:" else value_end(t, i))
        return i + 1
    return re.compile(r"[^\s,\]}/]+").match(t, i).end()


def members(t: str) -> tuple[int, dict[str, tuple[int, int]]]:
    """(index of the bar's {, {key: (value start, value end)}). A list of bars: the first one."""
    i = skip_blank(t, 0)
    if t[i] == "[":
        i = skip_blank(t, i + 1)
    if t[i] != "{":
        raise ValueError("not a waybar config")
    start, out = i, {}
    i = skip_blank(t, i + 1)
    while t[i] != "}":
        if t[i] == ",":
            i = skip_blank(t, i + 1)
            continue
        end = value_end(t, i)
        key = json.loads(t[i:end])
        v = skip_blank(t, skip_blank(t, end) + 1)
        out[key] = (v, value_end(t, v))
        i = skip_blank(t, out[key][1])
    return start, out


def loads(t: str):
    """json.loads for JSON with comments and trailing commas."""
    out, i = [], 0
    while i < len(t):
        if t[i] == '"':
            j = value_end(t, i)
            out.append(t[i:j])
            i = j
        elif t.startswith(("//", "/*"), i):
            i = skip_blank(t, i)
            out.append(" ")
        else:
            out.append(t[i])
            i += 1
    clean, text = [], "".join(out)
    i = 0
    while i < len(text):
        if text[i] == '"':
            j = value_end(text, i)
            clean.append(text[i:j])
            i = j
        elif text[i] == "," and text[skip_blank(text, i + 1):][:1] in ("]", "}"):
            i += 1
        else:
            clean.append(text[i])
            i += 1
    return json.loads("".join(clean))


def set_member(t: str, key: str, value) -> str:
    """Replace the value of a top-level key, or add it first in the object."""
    start, have = members(t)
    dumped = json.dumps(value, ensure_ascii=False)
    if key in have:
        a, b = have[key]
        return t[:a] + dumped + t[b:]
    return t[:start + 1] + f"\n  {json.dumps(key)}: {dumped}," + t[start + 1:]


# ---------- waybar ----------

LISTS = ("modules-left", "modules-center", "modules-right")
# our modules, the stock ones whose place they take, and the list they join when there is none
MODULES = (
    (("custom/hyprcal", "custom/hyprbell"), ("clock",), "modules-center"),
    (("custom/wifi",), ("network",), "modules-right"),
    (("custom/mic", "custom/sound"), ("pulseaudio", "wireplumber"), "modules-right"),
)
INCLUDE = f"~/.config/waybar/{NAME}.jsonc"


def bar_modules(text: str, replaced: dict[str, list[str]]) -> tuple[str, dict[str, list[str]]]:
    """The config with our modules in the bar. `replaced` is what earlier runs took out."""
    bar = loads(text)
    bar = bar[0] if isinstance(bar, list) else bar
    # modules already placed, in the bar or inside a group
    placed = {m for v in [bar] + [v for v in bar.values() if isinstance(v, dict)]
              for k in (*LISTS, "modules") for m in (v.get(k) or [])}
    lists = {k: list(bar.get(k) or []) for k in LISTS}
    replaced = {k: list(v) for k, v in replaced.items()}
    for ours, stock, home in MODULES:
        new = [m for m in ours if m not in placed]
        if not new:
            continue
        for k in LISTS:
            hit = next((m for m in lists[k] if m.split("#")[0] in stock), None)
            if hit and len(new) == len(ours):
                i = lists[k].index(hit)
                lists[k][i:i + 1] = new
                replaced[hit] = new
                break
        else:
            lists[home] += new
    for k, v in lists.items():
        if v != list(bar.get(k) or []):
            text = set_member(text, k, v)
    inc = bar.get("include") or []
    inc = [inc] if isinstance(inc, str) else inc
    added = any(m not in placed for ours, _s, _h in MODULES for m in ours)
    if added and INCLUDE not in inc:
        text = set_member(text, "include", [*inc, INCLUDE])
    loads(text)  # still valid?
    return text, replaced


def unwire_bar(text: str, replaced: dict[str, list[str]]) -> str:
    bar = loads(text)
    bar = bar[0] if isinstance(bar, list) else bar
    inc = bar.get("include") or []
    inc = [inc] if isinstance(inc, str) else inc
    if INCLUDE not in inc:
        return text  # not wired by us
    ours = {m for group, _s, _h in MODULES for m in group}
    for k in LISTS:
        old = list(bar.get(k) or [])
        new = []
        for m in old:
            back = next((stock for stock, mods in replaced.items() if mods and mods[0] == m), None)
            if back:
                new.append(back)
            elif m not in ours:
                new.append(m)
        if new != old:
            text = set_member(text, k, new)
    text = set_member(text, "include", [i for i in inc if i != INCLUDE])
    loads(text)
    return text


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def wire_waybar(files: Files) -> None:
    d = CONFIG / "waybar"
    cfg = next((p for p in (d / "config.jsonc", d / "config") if p.exists()), None)
    if cfg is None:
        print("  no waybar config: the widgets open from their keys only")
        return
    state = load_state()
    try:
        new, replaced = bar_modules(cfg.read_text(), state.get("waybar", {}))
    except (ValueError, IndexError, AttributeError) as e:
        print(f"  note: could not read {tilde(cfg)} ({e}); add the modules by hand, see the README")
        return
    if INCLUDE not in new:
        return  # everything was in the bar already
    files.write(d / f"{NAME}.jsonc", (HERE / "waybar-modules.jsonc").read_text(), backup=False)
    files.write(d / f"{NAME}.css", (HERE / "waybar-modules.css").read_text().replace("@THEME@", str(THEME)), backup=False)
    files.write(cfg, new)
    css = d / "style.css"
    stock = Path("/etc/xdg/waybar/style.css")
    old = css.read_text() if css.exists() else stock.read_text() if stock.exists() else ""
    imp = f'@import url("{NAME}.css");'
    if imp not in old:
        files.write(css, f"{imp}\n{old}")
    if replaced != state.get("waybar") and not files.dry:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps({**state, "waybar": replaced}, indent=2) + "\n")


# ---------- mako ----------

def wire_mako(files: Files) -> None:
    conf = CONFIG / "mako/config"
    if conf.exists() and "omarchy/current/theme/mako.ini" not in conf.read_text():
        files.write(conf, f"include={THEME}/mako.ini\n{conf.read_text()}")


# ---------- a whole desktop ----------

def starter(files: Files, keymap: str, variant: str) -> None:
    root = HERE / "starter"
    for src in sorted(p for p in root.rglob("*") if p.is_file()):
        dst = CONFIG / src.relative_to(root)
        if dst.exists() and not generated_by_hyprland(dst):
            print(f"  kept your {tilde(dst)}")
            continue
        text = src.read_text()
        for k, v in {"@HOME@": str(HOME), "@THEME@": str(THEME), "@KEYMAP@": keymap, "@VARIANT@": variant}.items():
            text = text.replace(k, v)
        files.write(dst, text)


def generated_by_hyprland(p: Path) -> bool:
    """Hyprland's own example config, written when it starts without one."""
    return p.name == "hyprland.conf" and re.search(r"^\s*autogenerated\s*=\s*1", p.read_text(), re.M) is not None


def remove(files: Files) -> None:
    conf = CONFIG / "hypr/hyprland.conf"
    if conf.exists():
        files.write(conf, strip_block(conf.read_text()))
    files.delete(CONFIG / f"hypr/{NAME}.conf")
    d = CONFIG / "waybar"
    for cfg in (d / "config.jsonc", d / "config"):
        if cfg.exists():
            files.write(cfg, unwire_bar(cfg.read_text(), load_state().get("waybar", {})))
    css = d / "style.css"
    if css.exists():
        files.write(css, css.read_text().replace(f'@import url("{NAME}.css");\n', ""))
    for f in (d / f"{NAME}.jsonc", d / f"{NAME}.css", STATE):
        files.delete(f)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("apply", "remove"))
    ap.add_argument("--starter", action="store_true")
    ap.add_argument("--keymap", default="us")
    ap.add_argument("--variant", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    files = Files(a.dry_run)
    if a.what == "remove":
        remove(files)
        return 0
    if a.starter:
        starter(files, a.keymap, a.variant)
    wire_hypr(files)
    wire_waybar(files)
    wire_mako(files)
    return 0


if __name__ == "__main__":
    sys.exit(main())
