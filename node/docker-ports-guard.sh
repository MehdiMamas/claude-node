#!/usr/bin/env bash
# Drops outside traffic to the Coolify proxy's published ports (80, 443) in Docker's DOCKER-USER chain;
# only lo and tailscale0 may reach them. ufw cannot do this: Docker publishes ports before ufw sees them.
# Method: https://docs.docker.com/engine/network/firewall-iptables/ (DOCKER-USER, conntrack original port,
# because the packet is already DNATed to the container there). Idempotent; run as root after docker.service.
set -euo pipefail

PORTS=(80 443)
for ipt in iptables ip6tables; do
  command -v "$ipt" >/dev/null 2>&1 || continue
  "$ipt" -w -L DOCKER-USER -n >/dev/null 2>&1 || continue # no such chain (for example IPv6 off in Docker)
  for port in "${PORTS[@]}"; do
    for proto in tcp udp; do
      rule=(-p "$proto" -m conntrack --ctorigdstport "$port" --ctdir ORIGINAL ! -i lo ! -i tailscale0 -j DROP)
      "$ipt" -w -C DOCKER-USER "${rule[@]}" 2>/dev/null || "$ipt" -w -I DOCKER-USER "${rule[@]}"
    done
  done
done
