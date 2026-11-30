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
apt-get "${APT[@]}" install -y flatpak plasma-discover-backend-flatpak
# KRdp: remote take-over of the live session. Not in releases older than Ubuntu 24.10.
if apt-cache show krdp >/dev/null 2>&1; then
  apt-get "${APT[@]}" install -y krdp
else
  echo "warning: no krdp package in this release; remote take-over skipped" >&2
fi
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

echo "== plasma: Chrome"
"$SRC/chrome.sh"

echo "== plasma: board window (kept below every other window by a KWin rule)"
install -d -o $U -g $U $H/.config $H/.config/systemd $H/.config/systemd/user
install -o $U -g $U -m 0644 "$SRC/systemd/user/claude-board-window.service" $H/.config/systemd/user/claude-board-window.service
# Force = 2 for each rule. Match on the window class set by --class in the unit.
once $H/.config/kwinrulesrc 0644 <<'RULES'
[General]
count=1
rules=claude-node-board

[claude-node-board]
Description=claude-node board is the desktop
wmclass=claude-node-board
wmclassmatch=1
below=true
belowrule=2
noborder=true
noborderrule=2
skiptaskbar=true
skiptaskbarrule=2
skippager=true
skippagerrule=2
skipswitcher=true
skipswitcherrule=2
RULES

echo "== plasma: lid, autologin, lock"
# Lid closed: lock on AC (keeps Remote Control and Docker running), sleep on battery.
# LockScreen=32, Sleep=1 (PowerDevil action ids).
once $H/.config/powerdevilrc 0644 <<'POWER'
[AC][SuspendAndShutdown]
LidAction=32

[Battery][SuspendAndShutdown]
LidAction=1
POWER
install -d -m 0755 /etc/sddm.conf.d
printf '[Autologin]\nUser=%s\nSession=plasma\n' "$U" >/etc/sddm.conf.d/claude-node-autologin.conf
# Autologin so KRdp has a session to share, then lock at once so power-on never lands in an open session.
once $H/.config/autostart/claude-node-lock.desktop 0644 <<'LOCK'
[Desktop Entry]
Type=Application
Name=Lock at login
Exec=loginctl lock-session
LOCK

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
# krdpserver needs a username and password: set once in System Settings > Remote Desktop.
if systemctl --user -M $U@ cat app-org.kde.krdpserver.service >/dev/null 2>&1; then
  systemctl --user -M $U@ enable app-org.kde.krdpserver.service
fi
