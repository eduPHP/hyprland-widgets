#!/usr/bin/env bash
# Turn a stock Ubuntu (26.04, GNOME or not) into the Hyprland desktop of this repository:
#
#   wget -qO- https://raw.githubusercontent.com/eduPHP/hyprland-widgets/main/install.sh | bash
#
# or, from a clone, ./install.sh. It asks for your sudo password once and nothing else, and it can
# run again at any time: it only does what is missing.
#
#   --theme NAME      start with this theme (default tokyo-night; a theme already set is kept)
#   --keep-login      leave the login screen alone (default: SDDM with hyprlogin takes over from GDM)
#   --no-bluetooth    skip hyprbt, the only part that has to be compiled (Quickshell, 5 to 15 minutes)
#   --hyprspot        also install the Spotify mini player (it then needs your own Spotify keys)
#   --dry-run         say what it would do, change nothing
#   --uninstall       back to the login screen and configs from before; the apt packages stay
#
# GNOME is never removed: it stays in the session list of the login screen. Packages are only ever
# added (apt runs with --no-remove), and every config file that exists is copied before it changes.
set -euo pipefail

REPO_URL=https://github.com/eduPHP/hyprland-widgets.git
FONT_VERSION=v3.5.1
FONT_SHA256=04d5e8f903693f9dd13e16f867e994834e681eb3c72c0d337a770dcda09010cf

if [[ -t 1 ]]; then B=$'\e[1m' G=$'\e[32m' Y=$'\e[33m' R=$'\e[31m' N=$'\e[0m'; else B='' G='' Y='' R='' N=''; fi
step() { printf '\n%s==> %s%s\n' "$B" "$1" "$N"; }
ok() { printf '  %s✓%s %s\n' "$G" "$N" "$1"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$1"; WARNINGS+=("$1"); }
die() { printf '\n%serror:%s %s\n' "$R" "$N" "$1" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
WARNINGS=()

# Everything is in functions and main runs on the last line, so a download cut short by the network
# (wget | bash) never runs half a script.

# ---------- what gets installed ----------

# the widgets themselves
PKGS=(git curl xz-utils ca-certificates fontconfig jq
  python3 python3-gi python3-gi-cairo python3-dbus gir1.2-gtk-4.0 gir1.2-gdkpixbuf-2.0
  libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0 webp-pixbuf-loader adwaita-icon-theme
  network-manager iw iputils-ping systemd-resolved
  pipewire pipewire-bin pipewire-pulse wireplumber pavucontrol
  upower power-profiles-daemon wlsunset htop
  libglib2.0-bin libnotify-bin procps xdg-utils wl-clipboard swaybg
  hyprlock hypridle)
# the desktop around them, when there is no Hyprland config yet
DESKTOP_PKGS=(hyprland xdg-desktop-portal-hyprland xdg-desktop-portal-gtk hyprpolkitagent qt6-wayland
  waybar mako-notifier fuzzel alacritty nautilus btop blueman brightnessctl playerctl
  grim slurp hyprpicker cliphist)
# (sddm recommends some theme; without one named here apt picks Budgie's, with its on-screen keyboard)
LOGIN_PKGS=(sddm sddm-theme-maldives weston qml6-module-qtquick qml6-module-qtquick-effects qt6-image-formats-plugins)
QUICKSHELL_PKGS=(bluez cmake ninja-build pkg-config g++ qt6-base-dev qt6-base-private-dev
  qt6-declarative-dev qt6-declarative-private-dev qt6-wayland-dev qt6-wayland-private-dev
  qt6-shadertools-dev libcli11-dev spirv-tools libwayland-dev libdrm-dev libgbm-dev libegl-dev
  wayland-protocols qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtquick-effects)

WIDGETS=(wifi-widget sound-widget hyprcal hyprpower hyprmenu hyprbell hyprkeys)
DAEMONS=(sound-widget hyprcal hyprpower hyprtheme hyprmenu hyprbell hyprkeys)
# "installing" while a whole desktop is being set up, "done" after: a run that stopped halfway is finished by the next
DESKTOP_STATE=${XDG_STATE_HOME:-$HOME/.local/state}/hyprland-widgets/desktop
DM_STATE=/var/lib/hyprland-widgets/previous-display-manager

# ---------- helpers ----------

run() { if ((DRY)); then echo "  + $*"; else "$@"; fi; }

quiet() {  # quiet COMMAND...: output goes to the log; on failure show its end
  if ((DRY)); then echo "  + $*"; return; fi
  echo "\$ $*" >>"$LOG"
  "$@" >>"$LOG" 2>&1 </dev/null && return
  tail -n 25 "$LOG" >&2
  die "that failed: $*
  The whole log is in $LOG. Running the installer again picks up where it stopped."
}

SUDO_LOOP=''
sudo_once() {  # one password at the start, kept alive until the end
  ((DRY)) && return
  have sudo || die "sudo is needed"
  sudo -n true 2>/dev/null || { echo "  Your password, for sudo (asked only now):"; sudo -v || die "sudo refused"; }
  (while kill -0 $$ 2>/dev/null; do sudo -n -v 2>/dev/null || true; sleep 45; done) >/dev/null 2>&1 &
  SUDO_LOOP=$!
  trap '[[ -n $SUDO_LOOP ]] && kill "$SUDO_LOOP" 2>/dev/null || true' EXIT
}

missing() {  # the packages of the list that aren't installed
  local p
  for p in "$@"; do
    [[ $(dpkg-query -W -f '${db:Status-Status}' "$p" 2>/dev/null) == installed ]] || echo "$p"
  done
}

APT_UPDATED=0
apt_install() {
  local want
  mapfile -t want < <(missing "$@")
  if ((${#want[@]} == 0)); then ok "packages already installed"; return; fi
  echo "  ${#want[@]} packages: ${want[*]}"
  local apt=(sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -o DPkg::Lock::Timeout=900)
  if ((!APT_UPDATED)); then quiet "${apt[@]}" update; APT_UPDATED=1; fi
  # --no-remove: stop rather than take anything off this computer
  quiet "${apt[@]}" install -y --no-remove -o Dpkg::Options::=--force-confold "${want[@]}"
  ok "packages installed"
}

link() {  # link TARGET LINK, keeping a real file that is already there
  if [[ -e $2 && ! -L $2 ]]; then run mv "$2" "$2.bak.$(date +%Y%m%d-%H%M%S)"; fi
  run mkdir -p "$(dirname "$2")"
  run ln -sfn "$1" "$2"
}

display_manager() { basename "$(readlink -f /etc/systemd/system/display-manager.service 2>/dev/null)" .service; }

# ---------- steps ----------

preflight() {
  step "Checking this computer"
  ((EUID != 0)) || die "run it as yourself, without sudo; it asks for the password when it needs to"
  # shellcheck disable=SC1091
  . /etc/os-release
  [[ $ID == ubuntu ]] || die "this installer is for Ubuntu (found $PRETTY_NAME); the README has the manual steps"
  dpkg --compare-versions "$VERSION_ID" ge 26.04 ||
    die "Ubuntu 26.04 or newer is needed (found $VERSION_ID): older releases don't package Hyprland 0.53"
  [[ $(dpkg --print-architecture) == amd64 ]] || die "only amd64 for now: the widgets look for x86_64 libraries"
  (($(df --output=avail -k "$HOME" | tail -1) > 6000000)) || die "6 GB of free disk space are needed"
  ok "$PRETTY_NAME, $(id -un)"

  STARTER=0 DESKTOP=0
  local conf=$HOME/.config/hypr/hyprland.conf
  if [[ ! -f $conf || $(cat "$DESKTOP_STATE" 2>/dev/null) == installing ]] || grep -Eq '^\s*autogenerated\s*=\s*1' "$conf"; then
    STARTER=1 DESKTOP=1
    ((DRY)) || echo installing >"$DESKTOP_STATE"
    ok "no Hyprland config yet: the whole desktop gets installed"
  elif [[ -f $DESKTOP_STATE ]]; then
    DESKTOP=1
    ok "the desktop is installed: adding what is missing"
  else
    ok "Hyprland is configured: only the widgets get wired in"
  fi
  # the layout chosen when Ubuntu was installed
  # shellcheck disable=SC1091
  KEYMAP=$(. /etc/default/keyboard 2>/dev/null; echo "${XKBLAYOUT:-us}")
  # shellcheck disable=SC1091
  VARIANT=$(. /etc/default/keyboard 2>/dev/null; echo "${XKBVARIANT:-}")
}

fetch_repo() {  # when piped from wget there is no clone yet: make one and carry on from it
  step "Fetching hyprland-widgets"
  apt_install git curl ca-certificates
  local dir=${HYPRLAND_WIDGETS_DIR:-$HOME/.local/share/hyprland-widgets}
  if [[ -d $dir/.git ]]; then quiet git -C "$dir" pull --ff-only
  else quiet git clone --depth 1 ${HYPRLAND_WIDGETS_REF:+--branch "$HYPRLAND_WIDGETS_REF"} "$REPO_URL" "$dir"; fi
  ok "$dir"
  if ((DRY)) && [[ ! -d $dir ]]; then echo "  (dry run: the rest runs from that clone)"; exit 0; fi
  HERE=$dir
}

font() {
  step "JetBrainsMono Nerd Font"
  # (grep reads everything: with -q it would close the pipe on fc-list, and pipefail would call that a failure)
  if fc-list 2>/dev/null | grep 'JetBrainsMonoNerdFont-Light.ttf' >/dev/null; then ok "already installed"; return; fi
  local tmp dst=$HOME/.local/share/fonts/JetBrainsMonoNerd
  if ((DRY)); then echo "  + download $FONT_VERSION into $dst"; return; fi
  tmp=$(mktemp -d)
  quiet curl -fL --retry 3 -o "$tmp/font.tar.xz" \
    "https://github.com/ryanoasis/nerd-fonts/releases/download/$FONT_VERSION/JetBrainsMono.tar.xz"
  echo "$FONT_SHA256  $tmp/font.tar.xz" | sha256sum -c --quiet - || die "the font download is damaged; run the installer again"
  mkdir -p "$dst"
  tar -xJf "$tmp/font.tar.xz" -C "$dst"
  rm -rf "$tmp"
  quiet fc-cache -f "$dst"
  ok "installed"
}

widgets() {
  step "Widgets"
  local w
  link "$HERE/hypr-ui" "$HOME/.config/hypr-ui"
  for w in "${WIDGETS[@]}"; do link "$HERE/$w/$w" "$HOME/.local/bin/$w"; done
  ok "${WIDGETS[*]}"
}

themes() {
  step "Themes"
  quiet "$HERE/omarchy-theme/install.sh"
  if [[ -e $HOME/.config/omarchy/current/theme ]]; then
    [[ -e $HOME/.config/omarchy/current/background ]] || quiet "$HERE/omarchy-theme/omarchy_theme.py" bg-next
    ok "keeping your theme: $(cat "$HOME/.config/omarchy/current/theme.name" 2>/dev/null)"
  else
    quiet "$HERE/omarchy-theme/omarchy_theme.py" set "$THEME"
    ok "$THEME"
  fi
  ((DRY)) || "$HERE/hypr-ui/theme.py" >>"$LOG" 2>&1 || true  # the hook does it too, but in the background
}

bluetooth() {
  step "Bluetooth panel (hyprbt)"
  if ((!BLUETOOTH)); then ok "skipped (--no-bluetooth)"; return; fi
  link "$HERE/hyprbt" "$HOME/.config/quickshell/hyprbt"
  # a Quickshell that no longer starts (Qt was upgraded under it) is built again
  if PATH="$HOME/.local/bin:$PATH" qs --version >/dev/null 2>&1; then ok "Quickshell already installed"; return; fi
  apt_install "${QUICKSHELL_PKGS[@]}"
  echo "  compiling Quickshell, 5 to 15 minutes..."
  run rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/hyprbt-build"
  quiet "$HERE/hyprbt/build-quickshell.sh"
  run rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/hyprbt-build"
  ok "Quickshell built"
}

wiring() {
  step "Hyprland, waybar and notifications"
  local args=(apply --keymap "$KEYMAP" --variant "$VARIANT")
  ((STARTER)) && args+=(--starter)
  ((DRY)) && args+=(--dry-run)
  python3 "$HERE/installer/wire.py" "${args[@]}"
  ok "wired"
}

lock_screen() {
  step "Lock screen (hyprlock-theme)"
  quiet "$HERE/hyprlock-theme/install.sh"
  ok "installed"
}

login_screen() {
  step "Login screen (hyprlogin)"
  local dm
  dm=$(display_manager)
  if ((!LOGIN)); then ok "left alone (--keep-login)"
  elif ((!DESKTOP)) && [[ $dm != sddm ]]; then
    ok "left alone: you use ${dm:-no display manager} with your own Hyprland config"
    LOGIN=0
  else
    if [[ $dm != sddm ]]; then
      # the two display managers share this question; answer it so apt doesn't ask
      ((DRY)) || echo "sddm shared/default-x-display-manager select sddm" | sudo debconf-set-selections
    fi
    apt_install "${LOGIN_PKGS[@]}"
    if ((DESKTOP && !DRY)); then  # sorts after what the packages bring
      printf '%s\n' '# written by hyprland-widgets/install.sh: the login screen on Wayland, without Xorg or an on-screen keyboard' \
        '[General]' 'DisplayServer=wayland' 'InputMethod=' 'GreeterEnvironment=' '' \
        '[Wayland]' 'CompositorCommand=weston --shell=kiosk' |
        sudo install -D -m 644 /dev/stdin /etc/sddm.conf.d/80-hyprland-widgets.conf
    fi
    quiet sudo "$HERE/hyprlogin/install.sh" --keymap "${KEYMAP%%,*}${VARIANT:+:${VARIANT%%,*}}"
    if [[ $dm != sddm ]]; then
      if ((!DRY)); then
        echo "$dm" | sudo install -D -m 644 /dev/stdin "$DM_STATE"
        echo /usr/bin/sddm | sudo tee /etc/X11/default-display-manager >/dev/null
      fi
      # for the next boot; the session that is open now isn't touched
      run sudo ln -sfn /usr/lib/systemd/system/sddm.service /etc/systemd/system/display-manager.service
    fi
    ok "installed; it shows at the next boot"
  fi

  # preselect Hyprland for the first login (you can still pick GNOME there)
  if ((STARTER && !DRY)); then
    if ((LOGIN)) && ! sudo test -s /var/lib/sddm/state.conf; then
      printf '[Last]\nSession=/usr/share/wayland-sessions/hyprland.desktop\nUser=%s\n' "$(id -un)" |
        sudo install -D -m 600 -o sddm -g sddm /dev/stdin /var/lib/sddm/state.conf
    fi
    if ((!LOGIN)) && have busctl; then
      sudo busctl call org.freedesktop.Accounts "/org/freedesktop/Accounts/User$(id -u)" \
        org.freedesktop.Accounts.User SetSession s hyprland >>"$LOG" 2>&1 || true
    fi
  fi
}

charge_rule() {  # battery charge modes, only on laptops that have them
  compgen -G '/sys/class/power_supply/BAT*/charge_types' >/dev/null || return 0
  [[ -e /etc/udev/rules.d/90-hyprpower-charge.rules ]] && return 0
  step "Battery charge modes (hyprpower)"
  if ! id -nG | grep -qw plugdev; then warn "you aren't in the plugdev group, so hyprpower can't change the charge mode"; return 0; fi
  quiet sudo "$HERE/hyprpower/install-charge-rule"
  ok "allowed without sudo"
}

hyprspot() {
  ((HYPRSPOT)) || return 0
  step "hyprspot (Spotify)"
  local dir=$HOME/.local/share/hyprspot
  [[ -L $HOME/.local/bin/hyprspot ]] && { ok "already installed"; return 0; }
  [[ -d $dir ]] || quiet git clone --depth 1 https://github.com/eduPHP/hyprspot.git "$dir"
  # without WAYLAND_DISPLAY its setup leaves the account screen for later
  quiet env -u WAYLAND_DISPLAY "$dir/setup.sh" -y
  ok "installed. In Hyprland, run: hyprspot setup"
}

start_now() {  # already inside Hyprland: no need to log out
  if [[ -z ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] || ((DRY)); then return 0; fi
  step "Starting"
  export PATH="$HOME/.local/bin:$PATH"
  hyprctl reload >/dev/null || true
  local d
  for d in "${DAEMONS[@]}"; do
    pgrep -f "/$d --daemon" >/dev/null || hyprctl dispatch exec "$HOME/.local/bin/$d --daemon" >/dev/null || true
  done
  if ((BLUETOOTH)) && ! pgrep -f 'qs -c hyprbt' >/dev/null; then hyprctl dispatch exec "$HOME/.local/bin/qs -c hyprbt -d" >/dev/null || true; fi
  pkill -SIGUSR2 -x waybar || true
  ok "the widgets are running"
}

check() {  # every widget has to load on this computer, not just be copied
  ((DRY)) && return 0
  step "Checking"
  local bad=0 c
  python3 - <<'PY' >>"$LOG" 2>&1 || { bad=1; warn "GTK 4 or gtk4-layer-shell doesn't load, see $LOG"; }
import cairo, dbus, gi
for n, v in (("Gtk", "4.0"), ("Gdk", "4.0"), ("Gtk4LayerShell", "1.0"), ("GdkPixbuf", "2.0"), ("PangoCairo", "1.0")):
    gi.require_version(n, v)
from gi.repository import Gdk, GdkPixbuf, Gtk, Gtk4LayerShell, PangoCairo
PY
  for c in "${WIDGETS[@]}" hyprtheme omarchy-theme hyprlock-theme; do
    [[ -x $HOME/.local/bin/$c ]] || { bad=1; warn "$c is missing from ~/.local/bin"; }
  done
  "$HERE/hyprlock-theme/hyprlock-theme" check >>"$LOG" 2>&1 || { bad=1; warn "hyprlock-theme check failed, see $LOG"; }
  if ((LOGIN)); then
    "$HERE/hyprlogin/hyprlogin" check 2>&1 | tee -a "$LOG" | grep -c 'yes  active theme' >/dev/null || { bad=1; warn "hyprlogin check failed, see $LOG"; }
  fi
  if have Hyprland; then
    Hyprland --verify-config --config "$HOME/.config/hypr/hyprland.conf" >>"$LOG" 2>&1 ||
      { bad=1; warn "Hyprland finds an error in its config, see $LOG"; }
  fi
  ((bad)) || ok "everything loads"
}

summary() {
  step "Done"
  if ((DRY)); then echo "  Dry run: nothing was changed."; return; fi
  if [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]]; then echo "  Super+Space opens the start menu."
  elif ((LOGIN)); then echo "  Restart the computer: the new login screen opens Hyprland. GNOME is still there, in the session list."
  else echo "  Log out and pick Hyprland in the login screen's session list."; fi
  echo "  On the empty desktop you'll see the shortcuts. The log is in $LOG."
  if ((${#WARNINGS[@]})); then printf '  %s!%s %s\n' "$Y" "$N" "${#WARNINGS[@]} thing(s) need a look, marked with ! above"; exit 1; fi
}

uninstall() {
  step "Removing hyprland-widgets"
  sudo_once
  local w
  for w in "${DAEMONS[@]}"; do
    [[ -x $HOME/.local/bin/$w ]] && ((!DRY)) && { "$HOME/.local/bin/$w" quit >/dev/null 2>&1 || true; }
  done
  if ((DRY)); then python3 "$HERE/installer/wire.py" remove --dry-run; else python3 "$HERE/installer/wire.py" remove; fi
  quiet "$HERE/hyprlock-theme/install.sh" --uninstall
  if [[ -d /usr/share/sddm/themes/hyprlogin ]]; then quiet sudo "$HERE/hyprlogin/install.sh" --uninstall; fi
  if [[ -f $DM_STATE ]]; then
    local dm unit
    dm=$(cat "$DM_STATE") unit=/usr/lib/systemd/system/$dm.service
    if [[ -n $dm && -f $unit ]]; then
      run sudo ln -sfn "$unit" /etc/systemd/system/display-manager.service
      # the program isn't always named like its service (gdm runs gdm3)
      ((DRY)) || sed -n 's/^ExecStart=[-+!@:]*\([^ ]*\).*/\1/p' "$unit" | head -1 | sudo tee /etc/X11/default-display-manager >/dev/null
      ok "the login screen is $dm again from the next boot"
    fi
    run sudo rm -f "$DM_STATE" /etc/sddm.conf.d/80-hyprland-widgets.conf
  fi
  run rm -f "$DESKTOP_STATE"
  for w in "${WIDGETS[@]}" hyprtheme omarchy-theme omarchy-theme-menu omarchy-theme-{set,list,current,next,prev,refresh,bg,bg-next,undo}; do
    [[ -L $HOME/.local/bin/$w ]] && run rm -f "$HOME/.local/bin/$w"
  done
  for w in "$HOME/.config/hypr-ui" "$HOME/.config/quickshell/hyprbt" "$HOME/.config/omarchy/hooks/theme-set.d/hypr-ui"; do
    [[ -L $w ]] && run rm -f "$w"
  done
  ok "removed. Kept: the apt packages, the themes, your data in ~/.local/state and the rest of ~/.config"
}

main() {
  DRY=0 LOGIN=1 BLUETOOTH=1 HYPRSPOT=0 UNINSTALL=0 THEME=tokyo-night
  local args=("$@")
  while (($#)); do
    case $1 in
      --theme) THEME=${2:?--theme needs a name}; shift ;;
      --theme=*) THEME=${1#*=} ;;
      --keep-login) LOGIN=0 ;;
      --no-bluetooth) BLUETOOTH=0 ;;
      --hyprspot) HYPRSPOT=1 ;;
      --dry-run) DRY=1 ;;
      --uninstall) UNINSTALL=1 ;;
      -h|--help) usage; exit 0 ;;
      *) die "unknown option: $1 (see --help)" ;;
    esac
    shift
  done

  LOG=${XDG_STATE_HOME:-$HOME/.local/state}/hyprland-widgets/install.log
  mkdir -p "$(dirname "$LOG")"
  HERE=$(cd "$(dirname "${BASH_SOURCE[0]:-}")" 2>/dev/null && pwd || true)
  local cloned=1
  [[ -n ${BASH_SOURCE[0]:-} && -f $HERE/installer/wire.py ]] || cloned=0

  if ((UNINSTALL)); then
    ((cloned)) || HERE=${HYPRLAND_WIDGETS_DIR:-$HOME/.local/share/hyprland-widgets}
    [[ -f $HERE/installer/wire.py ]] || die "no installation found in $HERE"
    uninstall
    return
  fi

  printf '%shyprland-widgets%s · Hyprland with its widgets, on Ubuntu\n' "$B" "$N"
  echo "--- $(date) ${args[*]:-}" >>"$LOG"
  preflight
  sudo_once
  if ((!cloned)); then fetch_repo; fi

  step "Packages"
  if ((DESKTOP)); then apt_install "${PKGS[@]}" "${DESKTOP_PKGS[@]}"; else apt_install "${PKGS[@]}"; fi
  font
  widgets
  themes
  bluetooth
  wiring
  lock_screen
  login_screen
  charge_rule
  hyprspot
  if ((DESKTOP && !DRY)); then echo done >"$DESKTOP_STATE"; fi
  start_now
  check
  summary
}

usage() {
  cat <<'TXT'
Install Hyprland with the hyprland-widgets desktop on Ubuntu 26.04 or newer.

  ./install.sh [options]

  --theme NAME      start with this theme (default tokyo-night; a theme already set is kept)
  --keep-login      leave the login screen alone (default: SDDM with hyprlogin takes over from GDM)
  --no-bluetooth    skip hyprbt, the only part that has to be compiled (5 to 15 minutes)
  --hyprspot        also install the Spotify mini player (it then needs your own Spotify keys)
  --dry-run         say what it would do, change nothing
  --uninstall       back to the login screen and configs from before; the apt packages stay
TXT
}

main "$@"
