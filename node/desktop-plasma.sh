#!/usr/bin/env bash
# Laptop profile of install.sh (--profile laptop): the board as the desktop of a Kubuntu (Plasma
# Wayland) laptop. Replaces desktop.sh there. Expects kubuntu-desktop and sddm (autoinstall/user-data-laptop
# installs them; on an existing Kubuntu they are already there). Run as root. Safe to run again.
# Config files the owner may edit later are written once and never overwritten. No secrets.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DEBIAN_FRONTEND=noninteractive
APT=(-o DPkg::Lock::Timeout=600)
U=claude
H=/home/$U

command -v plasmashell >/dev/null 2>&1 || echo "warning: plasmashell not found; install kubuntu-desktop for the desktop itself" >&2

# once PATH MODE: stdin -> PATH, only when PATH does not exist yet; owned by the claude user
once() {
  local tmp
  tmp="$(mktemp)"
  cat >"$tmp"
  if [ ! -e "$1" ]; then
    install -d -o $U -g $U "$(dirname "$1")"
    install -o $U -g $U -m "$2" "$tmp" "$1"
  fi
  rm -f "$tmp"
}

echo "== plasma: packages"
apt-get "${APT[@]}" update
# KRdp (remote take-over) needs Plasma 6 on Wayland: Ubuntu 26.04 or newer. Fail here, not half way.
# CLAUDE_NODE_ALLOW_NO_KRDP=1 is for CI on older runners only.
if ! apt-cache show krdp >/dev/null 2>&1; then
  if [ "${CLAUDE_NODE_ALLOW_NO_KRDP:-}" = 1 ]; then
    echo "warning: no krdp package in this release; continuing without it (CI only)" >&2
  else
    echo "error: the laptop profile needs Ubuntu 26.04 or newer (package krdp, Plasma 6 on Wayland); this release has none" >&2
    exit 1
  fi
fi
apt-get "${APT[@]}" install -y flatpak plasma-discover-backend-flatpak
apt-cache show krdp >/dev/null 2>&1 && apt-get "${APT[@]}" install -y krdp
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

echo "== plasma: Chrome"
"$SRC/chrome.sh"

echo "== plasma: board window (kept below every other window by a KWin rule)"
install -d -o $U -g $U $H/.config $H/.config/systemd $H/.config/systemd/user
install -o $U -g $U -m 0644 "$SRC/systemd/user/claude-board-window.service" $H/.config/systemd/user/claude-board-window.service
# Force = 2 for each rule. The Wayland app_id of Chrome comes from --class (Chromium sets it from that
# switch); substring match so a decorated id still hits. Unverified on the real laptop: docs/laptop.md.
BOARD_RULE='Description=claude-node board is the desktop
wmclass=claude-node-board
wmclassmatch=2
below=true
belowrule=2
noborder=true
noborderrule=2
skiptaskbar=true
skiptaskbarrule=2
skippager=true
skippagerrule=2
skipswitcher=true
skipswitcherrule=2'
RULES=$H/.config/kwinrulesrc
if [ ! -e "$RULES" ]; then
  printf '[General]\ncount=1\nrules=claude-node-board\n\n[claude-node-board]\n%s\n' "$BOARD_RULE" | once "$RULES" 0644
elif ! grep -q '^\[claude-node-board\]' "$RULES"; then
  # the owner already has window rules: add ours as its own group, keep theirs
  command -v kwriteconfig6 >/dev/null 2>&1 || { echo "error: $RULES exists and kwriteconfig6 is missing to add the board rule" >&2; exit 1; }
  while IFS='=' read -r k v; do
    kwriteconfig6 --file "$RULES" --group claude-node-board --key "$k" "$v"
  done <<<"$BOARD_RULE"
  old="$(kreadconfig6 --file "$RULES" --group General --key rules)"
  kwriteconfig6 --file "$RULES" --group General --key rules "${old:+$old,}claude-node-board"
  kwriteconfig6 --file "$RULES" --group General --key count "$(kreadconfig6 --file "$RULES" --group General --key count --default 0 | awk '{print $1+1}')"
  chown $U:$U "$RULES"
fi

echo "== plasma: lid, autologin, lock"
# Lid closed: lock on AC (keeps Remote Control and Docker running), sleep on battery.
# LockScreen=32, Sleep=1 (PowerDevil PowerButtonAction enum, checked in powerdevilenums.h).
once $H/.config/powerdevilrc 0644 <<'POWER'
[AC][SuspendAndShutdown]
LidAction=32

[Battery][SuspendAndShutdown]
LidAction=1
POWER
install -d -m 0755 /etc/sddm.conf.d
printf '[Autologin]\nUser=%s\nSession=plasma\n' "$U" >/etc/sddm.conf.d/claude-node-autologin.conf
# Autologin so KRdp has a session to share; the session locks the moment it starts (kscreenlocker LockOnStart,
# set system-wide so the first session is covered; the autostart entry is a second path to the same lock).
install -d -m 0755 /etc/xdg/autostart
printf '[Daemon]\nLockOnStart=true\n' >/etc/xdg/kscreenlockerrc
printf '[Desktop Entry]\nType=Application\nName=Lock at login\nExec=loginctl lock-session\n' >/etc/xdg/autostart/claude-node-lock.desktop

echo "== plasma: remote control without the Xvnc screen"
# The base unit waits for chrome.service and sets DISPLAY=:1; neither exists here.
once $H/.config/systemd/user/claude-remote-control.service.d/laptop.conf 0644 <<'DROP'
[Unit]
After=
Wants=

[Service]
Environment=
DROP

echo "== plasma: enable user units"
systemctl --user -M $U@ daemon-reload
systemctl --user -M $U@ enable claude-board-window
# krdpserver needs a username and password: set once in System Settings > Remote Desktop (see docs/laptop.md).
if systemctl --user -M $U@ cat app-org.kde.krdpserver.service >/dev/null 2>&1; then
  systemctl --user -M $U@ enable app-org.kde.krdpserver.service
else
  echo "warning: app-org.kde.krdpserver.service not found; remote take-over (KRdp) is not set up" >&2
fi
# First boot: the autologin session opened before the lock settings existed. Lock it now (no-op when nobody is logged in).
loginctl lock-sessions || true
