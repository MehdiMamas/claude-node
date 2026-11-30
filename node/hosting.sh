#!/usr/bin/env bash
# Opt-in hosting step (install.sh --hosting): Coolify (self-hosted deploys and Postgres) with its
# dashboard on the Tailscale IP only, plus cloudflared (Cloudflare Tunnel) for public pages.
# Run as root. Safe to run again. Needs Tailscale up. Prints no secrets; no token is in this repo.
# Sources, read 2026-11-30:
#   install + ports + docker-compose.custom.yml override: https://coolify.io/docs/get-started/installation
#   firewall ports 8000, 6001, 6002:                      https://coolify.io/docs/core/infrastructure/servers/firewall
#   cloudflared apt repo:                                 https://pkg.cloudflare.com/
#   tunnel with Coolify:                                  https://coolify.io/docs/integrations/networking/cloudflare/tunnels/all-resource
set -euo pipefail

# Pinned: the installer takes the version as its first argument; AUTOUPDATE=false keeps the pin.
# Bump it on purpose (and re-run), after reading the release notes.
COOLIFY_VERSION=4.7.10
COOLIFY_DIR=/data/coolify/source
PROXY_FILE=/data/coolify/proxy/docker-compose.yml
TOKEN_FILE=/etc/cloudflared/token

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
APT=(-o DPkg::Lock::Timeout=600)
arch="$(dpkg --print-architecture)"
case "$arch" in amd64 | arm64) ;; *) echo "unsupported arch: $arch" >&2; exit 1 ;; esac

# write_file PATH MODE: stdin -> PATH, only touches it when content differs
write_file() {
  local tmp
  tmp="$(mktemp)"
  cat >"$tmp"
  if [ -f "$1" ] && cmp -s "$tmp" "$1"; then rm -f "$tmp"; return 0; fi
  install -D -m "$2" "$tmp" "$1"
  rm -f "$tmp"
}

echo "== hosting: tailscale ip"
command -v tailscale >/dev/null 2>&1 || { echo "tailscale missing: run install.sh first" >&2; exit 1; }
TS_IP="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
[ -n "$TS_IP" ] || { echo "Tailscale is not up: run 'sudo tailscale up', then run this again" >&2; exit 1; }

# Docker starts after Tailscale, so the $TS_IP port binds cannot fail at boot.
write_file /etc/systemd/system/docker.service.d/50-claude-node-tailscale.conf 0644 <<'CONF'
[Unit]
After=tailscaled.service
Wants=tailscaled.service
CONF
systemctl daemon-reload

echo "== hosting: coolify $COOLIFY_VERSION (ports on the Tailscale IP only)"
# Written before the installer runs, so the dashboard is never published on all interfaces, not even briefly.
# Coolify's upgrade.sh adds this file to every compose call. Container ports stay 8080, 6001, 6002.
install -d -m 0755 "$COOLIFY_DIR"
write_file "$COOLIFY_DIR/docker-compose.custom.yml" 0644 <<YML
services:
  coolify:
    ports: !override
      - "$TS_IP:8000:8080"
      - "$TS_IP:6001:6001"
      - "$TS_IP:6002:6002"
YML
# The proxy (Traefik) publishes 80 and 443 on all interfaces by default. On its first start Coolify reads
# this file from disk when its database has no proxy config yet (GetProxyConfiguration::backfillFromDisk,
# v4.7.10), so write it first, only if absent (a copy edited in the UI is never overwritten). It is the
# default Coolify generates, minus the dashboard port 8080, with ports on loopback: cloudflared connects
# on localhost. docker-ports-guard (below) covers the case that the UI regenerates the file.
if [ ! -e "$PROXY_FILE" ]; then
  install -d -m 0755 "$(dirname "$PROXY_FILE")"
  write_file "$PROXY_FILE" 0644 <<'YML'
name: coolify-proxy
networks:
  coolify:
    external: true
services:
  traefik:
    container_name: coolify-proxy
    image: 'traefik:v3.8'
    restart: unless-stopped
    extra_hosts:
      - 'host.docker.internal:host-gateway'
    networks:
      - coolify
    ports:
      - '127.0.0.1:80:80'
      - '127.0.0.1:443:443'
      - '127.0.0.1:443:443/udp'
    healthcheck:
      test: 'wget -qO- http://localhost:80/ping || exit 1'
      interval: 4s
      timeout: 2s
      retries: 5
    volumes:
      - '/var/run/docker.sock:/var/run/docker.sock:ro'
      - '/data/coolify/proxy:/traefik'
    command:
      - '--ping=true'
      - '--ping.entrypoint=http'
      - '--api.dashboard=true'
      - '--entrypoints.http.address=:80'
      - '--entrypoints.https.address=:443'
      - '--entrypoints.http.http.encodequerysemicolons=true'
      - '--entryPoints.http.http2.maxConcurrentStreams=250'
      - '--entrypoints.https.http.encodequerysemicolons=true'
      - '--entryPoints.https.http2.maxConcurrentStreams=250'
      - '--entrypoints.https.http3'
      - '--providers.file.directory=/traefik/dynamic/'
      - '--providers.file.watch=true'
      - '--certificatesresolvers.letsencrypt.acme.httpchallenge=true'
      - '--certificatesresolvers.letsencrypt.acme.httpchallenge.entrypoint=http'
      - '--certificatesresolvers.letsencrypt.acme.storage=/traefik/acme.json'
      - '--api.insecure=false'
    labels:
      - traefik.enable=false
      - coolify.managed=true
      - coolify.proxy=true
YML
fi
running="$(docker inspect coolify --format '{{.Config.Image}}' 2>/dev/null | sed 's/.*://' || true)"
if [ ! -f "$COOLIFY_DIR/.env" ] || [ "$running" != "$COOLIFY_VERSION" ]; then
  # The installer is also the upgrader: for an existing install it runs /data/coolify/source/upgrade.sh
  # with the version (and the matching helper version) it resolves, which upgrade.sh alone cannot do.
  inst="$(mktemp)"
  curl -fsSL https://cdn.coollabs.io/coolify/install.sh -o "$inst"
  AUTOUPDATE=false bash "$inst" "$COOLIFY_VERSION"
  rm -f "$inst"
else
  echo "coolify $running already installed"
fi

echo "== hosting: firewall guard for ports 80 and 443 (DOCKER-USER)"
install -D -m 0755 "$(dirname "${BASH_SOURCE[0]}")/docker-ports-guard.sh" /usr/local/lib/claude-node/docker-ports-guard.sh
write_file /etc/systemd/system/docker-ports-guard.service 0644 <<'UNIT'
[Unit]
Description=Drop outside traffic to container ports 80 and 443 (only lo and tailscale0 may reach them)
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/lib/claude-node/docker-ports-guard.sh

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable docker-ports-guard
systemctl restart docker-ports-guard

echo "== hosting: metrics and telemetry off (best effort)"
# Sentinel (server metrics) is a setting stored in Coolify's own database; the installer has no flag for it.
# If the tables differ in a later Coolify version this only warns; docs/hosting.md has the same two clicks.
if docker exec coolify-db psql -U coolify -d coolify -qc \
  "UPDATE server_settings SET is_sentinel_enabled=false, is_metrics_enabled=false; UPDATE instance_settings SET do_not_track=true;" \
  >/dev/null 2>&1; then
  echo "metrics and telemetry off"
else
  echo "could not switch metrics off: do it in the dashboard (docs/hosting.md)" >&2
fi

echo "== hosting: cloudflared"
# Refreshed on every run (write_file only touches it when it changed), so a rotated key is picked up.
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | write_file /usr/share/keyrings/cloudflare-main.gpg 0644
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' \
  >/etc/apt/sources.list.d/cloudflared.list
apt-get "${APT[@]}" update
apt-get "${APT[@]}" install -y cloudflared

# The token never comes from this repo: the owner creates $TOKEN_FILE on the node (docs/hosting.md).
install -d -m 0700 /etc/cloudflared
write_file /etc/systemd/system/cloudflared.service 0644 <<UNIT
[Unit]
Description=Cloudflare Tunnel
After=network-online.target
Wants=network-online.target
# Starts only once the owner has put the token on the node.
ConditionPathExists=$TOKEN_FILE

[Service]
Type=simple
DynamicUser=yes
LoadCredential=token:$TOKEN_FILE
ExecStart=/usr/bin/cloudflared --no-autoupdate tunnel run --token-file %d/token
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable cloudflared
if [ -s "$TOKEN_FILE" ]; then
  systemctl restart cloudflared
else
  echo "cloudflared enabled but not started: no token yet. Owner step: see docs/hosting.md"
fi

echo "== hosting: done"
echo "Dashboard: http://$TS_IP:8000 (tailnet only). Next steps: docs/hosting.md"
