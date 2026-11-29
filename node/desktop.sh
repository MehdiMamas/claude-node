#!/usr/bin/env bash
# Chrome and VNC step of install.sh: a virtual screen (Xvnc on 127.0.0.1:5901), Openbox,
# gnome-keyring and Google Chrome stable as systemd user units of the claude user.
# Run as root (install.sh does). Safe to run again. Prints no secrets.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DEBIAN_FRONTEND=noninteractive
arch="$(dpkg --print-architecture)"
case "$arch" in amd64 | arm64) ;; *) echo "unsupported arch: $arch" >&2; exit 1 ;; esac

echo "== desktop: packages"
apt-get -o DPkg::Lock::Timeout=600 install -y tigervnc-standalone-server openbox gnome-keyring \
  libsecret-tools dbus-user-session x11-utils gpg ca-certificates

echo "== desktop: Google Chrome stable ($arch)"
if [ ! -s /etc/apt/keyrings/google-chrome.gpg ]; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | gpg --dearmor --yes -o /etc/apt/keyrings/google-chrome.gpg
fi
echo "deb [arch=$arch signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
  >/etc/apt/sources.list.d/google-chrome.list
apt-get -o DPkg::Lock::Timeout=600 update
apt-get -o DPkg::Lock::Timeout=600 install -y google-chrome-stable

echo "== desktop: Chrome policy (Claude in Chrome blocked)"
# The node's Chrome holds every synced sign-in; with the extension on, any Claude session of the
# account could drive it. Blocked by local policy: disabled, data kept, not synced to other devices.
install -d -m 0755 /etc/opt/chrome/policies/managed
echo '{"ExtensionInstallBlocklist": ["fcoeoabgfenejglbffodgkkbkcdhcgfn"]}' >/etc/opt/chrome/policies/managed/claude-node.json

echo "== desktop: passwords (created once, never printed)"
sudo -u claude bash -s <<'CLAUDE'
set -euo pipefail
umask 077
mkdir -p "$HOME/.config/claude-node" "$HOME/.vnc"
if [ ! -s "$HOME/.config/claude-node/keyring.pass" ]; then
  head -c 24 /dev/urandom | base64 >"$HOME/.config/claude-node/keyring.pass"
fi
if [ ! -s "$HOME/.vnc/passwd" ]; then
  # VNC passwords are limited to 8 characters.
  head -c 6 /dev/urandom | base64 | vncpasswd -f >"$HOME/.vnc/passwd"
fi
chmod 600 "$HOME/.config/claude-node/keyring.pass" "$HOME/.vnc/passwd"
CLAUDE

echo "== desktop: units"
install -d -o claude -g claude /home/claude/.config /home/claude/.config/systemd /home/claude/.config/systemd/user
for u in xvnc openbox keyring chrome; do
  install -o claude -g claude -m 0644 "$SRC/systemd/user/$u.service" "/home/claude/.config/systemd/user/$u.service"
done
systemctl --user -M claude@ daemon-reload
systemctl --user -M claude@ enable --now xvnc openbox keyring chrome
