# hyprkeys

The common shortcuts, on the empty desktop. When nothing is open on the workspace you are looking at, a
card on the wallpaper shows the keys that get you going. Open a window and it goes away; close the last
one and it comes back.

![hyprkeys: a card on the empty desktop with the keys to open things, handle windows and open the panels](../docs/screenshots/hyprkeys.png)

- **Your real keys.** Every row is looked up in Hyprland's own binds (`hyprctl binds -j`), so the card
  shows the keys as they are set on this computer. Rebind the terminal and the card follows on the next
  reload; an action without a key is left out.
- **Clickable.** What a command does, a click on its row does too (the start menu, the terminal, the panels).
- **Out of the way.** It sits on the bottom layer: over the wallpaper, under every window, and it never takes
  the keyboard. It waits 450 ms, so passing through an empty workspace doesn't flash it.
- **A welcome the first time.** On the first login the title says so, until you open something.
- **Easy to turn off.** The eye button hides it for good; `hyprkeys on` or the start menu
  (Learn › Shortcuts on the empty desktop) brings it back.

## Use

```
hyprkeys --daemon        run the resident process (Hyprland exec-once)
hyprkeys off | on        stop / start showing the card, for good
hyprkeys toggle          the same, flipping it
hyprkeys list            print the shortcuts in the terminal
hyprkeys quit            stop the daemon
```

## Install

[`install.sh`](../install.sh) at the top of the repository sets it up with everything else. By hand:

```bash
ln -s ~/code/hyprland-widgets/hyprkeys/hyprkeys ~/.local/bin/hyprkeys
```

and in `~/.config/hypr/autostart.conf`:

```ini
exec-once = hyprkeys --daemon
```

## Which shortcuts

The list is `SECTIONS` in [`binds.py`](binds.py): a name, an icon and what the bind has to do (dispatcher and
argument). Add a row there and it appears as soon as a bind matches it. When two binds do the same thing,
the one with Super wins, then the one with fewer keys.

## Files

| | |
|---|---|
| `hyprkeys` | the command: starts the daemon, on / off, list |
| `widget.py` | the card, and when it shows |
| `binds.py` | the rows from the real binds, and Hyprland's sockets (no GTK, tested in [`tests/`](../tests)) |
| `style.css` | what isn't in hypr-ui: the padding and the bigger key caps |
| `~/.local/state/hyprkeys/state.json` | whether it is on |
