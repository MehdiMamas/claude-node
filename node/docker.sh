#!/usr/bin/env bash
# Docker CE from Docker's apt repo (Ubuntu). Run as root (install.sh --profile laptop does).
# Safe to run again: does nothing when Docker CE is already installed (for example by Coolify's
# installer on a hosting node). Published container ports bypass ufw, so by default they bind to
# 127.0.0.1 only; expose a service with `tailscale serve`.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
APT=(-o DPkg::Lock::Timeout=600)

if dpkg-query -W -f='${Status}' docker-ce 2>/dev/null | grep -q 'install ok installed'; then
  echo "== docker: docker-ce already installed, skipped"
  exit 0
fi

echo "== docker: remove conflicting packages"
for p in docker.io docker-compose docker-compose-v2 docker-doc podman-docker containerd runc; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'install ok installed' && apt-get "${APT[@]}" remove -y "$p"
done

echo "== docker: apt repo"
apt-get "${APT[@]}" install -y ca-certificates curl
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
# shellcheck disable=SC1091
codename="$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")"
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
  >/etc/apt/sources.list.d/docker.list
apt-get "${APT[@]}" update

echo "== docker: install"
if [ ! -e /etc/docker/daemon.json ]; then
  install -d -m 0755 /etc/docker
  echo '{"ip": "127.0.0.1"}' >/etc/docker/daemon.json
fi
apt-get "${APT[@]}" install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
