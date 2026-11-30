#!/usr/bin/env bash
# Drops outside traffic to the Coolify proxy's published ports (80, 443) in Docker's DOCKER-USER chain.
# Scope: only connections Docker DNATed (a published port; container egress is SNAT and never matches),
# only the original destination port 80 or 443, only when they do not arrive on lo or tailscale0.
# ufw cannot do this: Docker publishes ports before ufw sees them.
# Method: https://docs.docker.com/engine/network/firewall-iptables/ (DOCKER-USER, conntrack original port,
# because the packet is already DNATed to the container there). Idempotent; run as root after docker.service.
set -euo pipefail

PORTS=(80 443)
for ipt in iptables ip6tables; do
  command -v "$ipt" >/dev/null 2>&1 || continue
  "$ipt" -w -L DOCKER-USER -n >/dev/null 2>&1 || continue # no such chain (for example IPv6 off in Docker)
  for port in "${PORTS[@]}"; do
    for proto in tcp udp; do
      base=(-p "$proto" -m conntrack --ctstate DNAT --ctorigdstport "$port" --ctdir ORIGINAL)
      # iptables allows one -i per rule: the DROP goes in first, then the two RETURNs above it
      "$ipt" -w -C DOCKER-USER "${base[@]}" -j DROP 2>/dev/null || "$ipt" -w -I DOCKER-USER "${base[@]}" -j DROP
      for iface in lo tailscale0; do
        "$ipt" -w -C DOCKER-USER -i "$iface" "${base[@]}" -j RETURN 2>/dev/null ||
          "$ipt" -w -I DOCKER-USER -i "$iface" "${base[@]}" -j RETURN
      done
    done
  done
done
