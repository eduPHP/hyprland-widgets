"""The shortcuts hyprkeys shows, and Hyprland's sockets. No GTK in here.

The card never promises a key that isn't there: every row is looked up in Hyprland's real binds
(`hyprctl binds -j`), so it shows the keys as they are set on this computer, and a row whose
action has no bind is left out.
"""

from __future__ import annotations

import json
import os
import re
import socket
import threading
from dataclasses import dataclass
from pathlib import Path

SHIFT, CTRL, ALT, SUPER = 1, 4, 8, 64
MODS = ((SUPER, "super"), (CTRL, "ctrl"), (ALT, "alt"), (SHIFT, "shift"))
MOD_MASK = SHIFT | CTRL | ALT | SUPER

KEY_NAMES = {"return": "enter", "escape": "esc", "backspace": "⌫", "print": "print", "comma": ",", "period": ".",
             "slash": "/", "left": "←", "right": "→", "up": "↑", "down": "↓", "space": "space", "tab": "tab"}
TERMINALS = r"(\S*/)?(alacritty|ghostty|kitty|foot|footclient|wezterm|gnome-terminal|ptyxis|konsole|xterm|xdg-terminal-exec)"
BROWSERS = r"(\S*/)?(omarchy-launch-browser|firefox|chromium|google-chrome|brave|zen|gtk-launch \"?\$\(xdg-settings get default-web-browser)"
FILES = r"(\S*/)?(nautilus|thunar|dolphin|nemo|pcmanfm)"


@dataclass(frozen=True)
class Want:
    """One row: what to call it and which binds do it."""
    text: str
    icon: str  # Nerd Font (material design)
    dispatcher: str = "exec"
    arg: str = ""  # a regex the whole argument must match
    upto: str = ""  # the argument of the last bind of a range (workspace 1 … 9)


WIDGET = r"(\S*/)?{}"
SECTIONS: tuple[tuple[str, tuple[Want, ...]], ...] = (
    ("open", (
        Want("start menu", "\U000f003b", arg=WIDGET.format("hyprmenu")),
        Want("terminal", "\U000f018d", arg=TERMINALS),
        Want("browser", "\U000f059f", arg=BROWSERS + r".*"),
        Want("files", "\U000f024b", arg=FILES + r"( --new-window)?"),
        Want("change theme", "\U000f03d8", arg=WIDGET.format("(hyprtheme|omarchy-theme-menu)")),
        Want("lock screen", "\U000f033e", arg=r".*(hyprlock|omarchy-system-lock|loginctl lock-session).*"),
    )),
    ("windows", (
        Want("close window", "\U000f0156", "killactive"),
        Want("move focus", "\U000f0041", "movefocus", "[lrud]"),
        Want("full screen", "\U000f0293", "fullscreen", "0?"),
        Want("float window", "\U000f0e57", "togglefloating"),
        Want("go to workspace", "\U000f0570", "workspace", "1", upto="9"),
        Want("move window there", "\U000f0dad", "movetoworkspace", "1", upto="9"),
    )),
    ("panels", (
        Want("wi-fi", "\U000f05a9", arg=WIDGET.format("wifi-widget")),
        Want("sound", "\U000f057e", arg=WIDGET.format("sound-widget")),
        Want("bluetooth", "\U000f00af", arg=r"(\S*/)?qs -c hyprbt ipc call bt toggle"),
        Want("calendar", "\U000f00ed", arg=WIDGET.format("hyprcal( full)?")),
        Want("power and display", "\U000f0079", arg=WIDGET.format("hyprpower")),
        Want("notifications", "\U000f009a", arg=WIDGET.format("hyprbell")),
    )),
)


@dataclass(frozen=True)
class Row:
    text: str
    icon: str
    keys: tuple[str, ...]
    run: str | None  # shell command when a click can do it


def key_name(b: dict) -> str:
    code = b.get("keycode") or 0
    if 10 <= code <= 19:  # the number row
        return str((code - 9) % 10)
    key = str(b.get("key", ""))
    return KEY_NAMES.get(key.lower(), key.lower())


def keycaps(b: dict) -> tuple[str, ...]:
    return tuple(n for bit, n in MODS if b.get("modmask", 0) & bit) + (key_name(b),)


def matches(want: Want, b: dict, arg: str | None = None) -> bool:
    return (b.get("dispatcher") == want.dispatcher and not b.get("submap") and not b.get("mouse")
            and re.fullmatch(want.arg if arg is None else arg, str(b.get("arg", "")).strip()) is not None)


def pick(binds: list[dict], want: Want, arg: str | None = None, mods: int | None = None) -> dict | None:
    """The bind to show: one with super first, then the one with the fewest keys."""
    found = [b for b in binds if matches(want, b, arg) and key_name(b)
             and (mods is None or b.get("modmask", 0) & MOD_MASK == mods)]
    return min(found, key=lambda b: (not b["modmask"] & SUPER, len(keycaps(b))), default=None)


def rows(binds: list[dict]) -> list[tuple[str, list[Row]]]:
    """[(section, [Row, ...]), ...] with only what is really bound."""
    out = []
    for section, wants in SECTIONS:
        got = []
        for w in wants:
            b = pick(binds, w)
            if not b:
                continue
            keys = keycaps(b)
            if w.upto:
                last = pick(binds, w, w.upto, b["modmask"] & MOD_MASK)
                if last:
                    keys = (*keys[:-1], f"{keys[-1]} – {key_name(last)}")
            elif w.dispatcher == "movefocus":
                keys = (*keys[:-1], "←↑↓→" if keys[-1] in "←↑↓→" else keys[-1])
            got.append(Row(w.text, w.icon, keys, b["arg"] if w.dispatcher == "exec" else None))
        if got:
            out.append((section, got))
    return out


# ---------- Hyprland ----------

def socket2() -> Path | None:
    run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "hypr"
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig and (run / sig / ".socket2.sock").exists():
        return run / sig / ".socket2.sock"
    socks = sorted(run.glob("*/.socket2.sock"), key=lambda p: p.stat().st_mtime, reverse=True)
    return socks[0] if socks else None


def request(what: str) -> str:
    path = socket2()
    if not path:
        return ""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        try:
            s.settimeout(1)
            s.connect(str(path.with_name(".socket.sock")))
            s.sendall(what.encode())
            buf = b""
            while chunk := s.recv(65536):
                buf += chunk
            return buf.decode(errors="replace")
        except OSError:
            return ""


def query(what: str) -> list:
    try:
        out = json.loads(request(f"j/{what}") or "[]")
    except ValueError:
        return []
    return out if isinstance(out, list) else []


def empty_monitor(monitors: list[dict], workspaces: list[dict]) -> tuple[str, str] | None:
    """(monitor, workspace) when the focused monitor's workspace has no window, else None."""
    mon = next((m for m in monitors if m.get("focused")), None)
    if not mon or (mon.get("specialWorkspace") or {}).get("name"):
        return None
    active = mon.get("activeWorkspace") or {}
    ws = next((w for w in workspaces if w.get("id") == active.get("id")), None)
    if ws and ws.get("windows", 0) > 0:
        return None
    return mon["name"], str(active.get("name", ""))


EVENTS = {"openwindow", "closewindow", "movewindow", "movewindowv2", "workspace", "workspacev2", "focusedmon",
          "activespecial", "moveworkspace", "monitoradded", "monitorremoved", "configreloaded"}


def listen(on_change, stop: threading.Event | None = None) -> None:
    """Call `on_change(event)` for each event that can empty or fill a workspace, forever (run in a
    thread). Reconnects when Hyprland restarts; "connected" is sent first each time."""
    stop = stop or threading.Event()
    while not stop.is_set():
        path = socket2()
        if path:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                try:
                    s.connect(str(path))
                    on_change("connected")
                    buf = b""
                    while chunk := s.recv(4096):
                        *lines, buf = (buf + chunk).split(b"\n")
                        for line in lines:
                            ev = line.decode(errors="replace").partition(">>")[0]
                            if ev in EVENTS:
                                on_change(ev)
                except OSError:
                    pass
        stop.wait(2)
