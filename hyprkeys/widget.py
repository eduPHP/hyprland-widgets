"""hyprkeys: the resident process. A GTK4 layer-shell card on the BOTTOM layer (over the wallpaper,
under the windows), shown while the focused workspace has no window. Driven over a unix socket by
the `hyprkeys` script."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as Layer  # noqa: E402

sys.path.insert(0, os.path.expanduser("~/.config/hypr-ui/gtk"))
import hypr_ui  # noqa: E402  shared look: tokens, base stylesheet
import binds  # noqa: E402

HERE = Path(__file__).resolve().parent
SHOW_AFTER = 450  # ms of an empty workspace before the card appears, so passing through one doesn't flash it
G = {"keyboard": "\U000f030c", "hide": "\U000f0209"}


def label(text="", *classes, xalign=0.0, hexpand=False):
    w = Gtk.Label(label=text, xalign=xalign, hexpand=hexpand)
    for c in classes:
        w.add_css_class(c)
    return w


def box(orientation, spacing, *children, **kw):
    b = Gtk.Box(orientation=orientation, spacing=spacing, **kw)
    for c in children:
        b.append(c)
    return b


def hbox(spacing=0, *children, **kw):
    return box(Gtk.Orientation.HORIZONTAL, spacing, *children, **kw)


def vbox(spacing=0, *children, **kw):
    return box(Gtk.Orientation.VERTICAL, spacing, *children, **kw)


class Card(Gtk.ApplicationWindow):
    def __init__(self, app: "App"):
        super().__init__(application=app, title="hyprkeys", resizable=False)
        self.app = app
        Layer.init_for_window(self)
        Layer.set_namespace(self, "hyprkeys")
        Layer.set_layer(self, Layer.Layer.BOTTOM)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)
        hypr_ui._clip_input(self)

        self.title = label("", "title")
        self.subtitle = label("", "subtitle")
        hide = Gtk.Button(label=G["hide"], valign=Gtk.Align.CENTER, tooltip_text="don't show this again")
        hide.add_css_class("icon")
        hide.connect("clicked", lambda *_: app.turn_off())
        header = hbox(10, label(G["keyboard"], "app-icon", xalign=0.5),
                      vbox(0, self.title, self.subtitle, hexpand=True, valign=Gtk.Align.CENTER), hide)
        self.columns = hbox(18, homogeneous=True)
        self.set_child(vbox(12, header, self.columns))
        self.get_child().add_css_class("popover")
        self.get_child().add_css_class("keys-card")

    def fill(self, sections, workspace: str, first: bool):
        self.title.set_text("welcome" if first else "shortcuts")
        self.subtitle.set_text("these keys get you going · they show up whenever nothing is open" if first
                               else f"nothing open on workspace {workspace}")
        while child := self.columns.get_first_child():
            self.columns.remove(child)
        for name, rows in sections:
            col = vbox(1, label(name, "section"))
            for r in rows:
                line = hbox(9, label(r.icon, "row-icon", xalign=0.5), label(r.text, "row-text", hexpand=True),
                            hbox(3, *(label(k, "key") for k in r.keys), valign=Gtk.Align.CENTER))
                line.add_css_class("row")
                if r.run:  # what a command does, a click can do too
                    line.add_css_class("click")
                    line.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                    click = Gtk.GestureClick()
                    click.connect("released", lambda _g, _n, _x, _y, cmd=r.run: binds.request(f"dispatch exec {cmd}"))
                    line.add_controller(click)
                col.append(line)
            self.columns.append(col)


class App(Gtk.Application):
    def __init__(self, sock: Path, state: Path):
        super().__init__(application_id="dev.edu.HyprKeys")
        self.sock_path, self.state_path = sock, state
        self.card: Card | None = None
        self.sections: list = []
        self.timer = 0
        self.first = not state.exists()

    def do_startup(self):
        Gtk.Application.do_startup(self)
        hypr_ui.load_css(HERE / "style.css")
        self.hold()
        self.card = Card(self)
        self._serve()
        threading.Thread(target=binds.listen, args=(lambda ev: GLib.idle_add(self.changed, ev),), daemon=True).start()

    def do_activate(self):
        pass

    # ---------- state ----------

    def enabled(self) -> bool:
        try:
            return json.loads(self.state_path.read_text()).get("enabled", True)
        except (OSError, ValueError, AttributeError):
            return True

    def save(self, on: bool):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps({"enabled": on}) + "\n")

    def turn_off(self):
        self.save(False)
        self.changed("off")
        subprocess.Popen(["notify-send", "-a", "hyprkeys", "Shortcuts hidden",
                          "Bring them back with: hyprkeys on"], stderr=subprocess.DEVNULL)

    # ---------- showing and hiding ----------

    def changed(self, event: str) -> bool:
        if event in ("connected", "configreloaded"):
            self.sections = binds.rows(binds.query("binds"))
        if event == "openwindow" and self.first and self.card.get_visible():
            self.first = False  # the welcome did its job
            self.save(True)
        if self._target() is None:
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            self.card.set_visible(False)
        elif self.card.get_visible():
            self._show()  # another workspace or monitor
        elif not self.timer:
            self.timer = GLib.timeout_add(SHOW_AFTER, self._show)
        return False

    def _target(self):
        if not self.enabled() or not self.sections:
            return None
        return binds.empty_monitor(binds.query("monitors"), binds.query("workspaces"))

    def _show(self) -> bool:
        self.timer = 0
        target = self._target()
        if target is None:
            self.card.set_visible(False)
            return False
        name, workspace = target
        for mon in Gdk.Display.get_default().get_monitors():
            if mon.get_connector() == name and Layer.get_monitor(self.card) != mon:
                Layer.set_monitor(self.card, mon)
        self.card.fill(self.sections, workspace, self.first)
        self.card.set_visible(True)
        return False

    # ---------- the socket ----------

    def _serve(self):
        self.sock_path.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(self.sock_path))
        srv.listen(4)
        srv.setblocking(False)
        self.srv = srv

        def ready(*_):
            conn, _addr = srv.accept()
            with conn:
                conn.settimeout(0.5)
                try:
                    cmd = conn.recv(256).decode(errors="replace").strip()
                except OSError:
                    return True
            if cmd == "quit":
                self.sock_path.unlink(missing_ok=True)
                self.quit()
            elif cmd == "refresh":
                self.changed("connected")
            return True

        GLib.io_add_watch(srv.fileno(), GLib.IO_IN, ready)


def main(sock: Path, state: Path):
    App(sock, state).run([])
