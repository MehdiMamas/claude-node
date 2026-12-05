#!/usr/bin/env bash
# Google Chrome stable from Google's apt repo, plus the policy that blocks Claude in Chrome.
# Shared by desktop.sh (server profile) and desktop-plasma.sh (laptop profile).
# Run as root. Safe to run again.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
arch="$(dpkg --print-architecture)"
case "$arch" in amd64 | arm64) ;; *) echo "unsupported arch: $arch" >&2; exit 1 ;; esac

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
