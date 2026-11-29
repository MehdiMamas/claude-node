#!/usr/bin/env bash
# Needs-you board step of install.sh: a tiny page (python3 stdlib, 127.0.0.1:8790) that shows
# which Claude sessions wait for the owner, fed by Claude Code http hooks. Published on the
# tailnet with `tailscale serve`, never on a public port.
# Run as root (install.sh does). Safe to run again. Prints no secrets.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DEBIAN_FRONTEND=noninteractive
PORT=8790

echo "== board: packages"
if ! { command -v python3 >/dev/null 2>&1 && command -v jq >/dev/null 2>&1; }; then
  apt-get -o DPkg::Lock::Timeout=600 update
  apt-get -o DPkg::Lock::Timeout=600 install -y python3 jq
fi

echo "== board: files"
install -d -m 0755 /usr/local/lib/claude-node-board
for f in board.py index.html app.js; do
  install -m 0644 "$SRC/board/$f" "/usr/local/lib/claude-node-board/$f"
done

echo "== board: peers file (created once, never overwritten)"
install -d -m 0755 /etc/claude-node
if [ ! -e /etc/claude-node/peers ]; then
  cat >/etc/claude-node/peers <<'PEERS'
# Other nodes whose boards this board should show: one base URL per line, http:// or https://.
# Example: https://pi.your-tailnet.ts.net
# Blank lines and # comments are ignored. Re-read every 10 s, no restart needed.
PEERS
  chmod 0644 /etc/claude-node/peers
fi

echo "== board: unit"
install -d -o claude -g claude /home/claude/.config /home/claude/.config/systemd /home/claude/.config/systemd/user
install -o claude -g claude -m 0644 "$SRC/systemd/user/claude-board.service" /home/claude/.config/systemd/user/claude-board.service
systemctl --user -M claude@ daemon-reload
systemctl --user -M claude@ enable claude-board
systemctl --user -M claude@ restart claude-board

echo "== board: hooks in the claude user's settings (merged, nothing else touched)"
sudo -u claude env PORT="$PORT" bash -s <<'CLAUDE'
set -euo pipefail
f="$HOME/.claude/settings.json"
mkdir -p "$HOME/.claude"
[ -s "$f" ] || echo '{}' >"$f"
tmp="$(mktemp "$f.XXXXXX")"
# Idempotent: drop any earlier board entry (matched by its URL), then add it back.
jq --arg url "http://127.0.0.1:$PORT/hooks/event" '
  def entry: {hooks: [{type: "http", url: $url, timeout: 5}]};
  def keep: map(select((.hooks // []) | any(.url == $url) | not));
  .hooks = (.hooks // {})
  | reduce ("SessionStart","SessionEnd","UserPromptSubmit","PostToolUse","PostToolUseFailure",
            "PermissionRequest","Notification","Stop") as $e
      (.; .hooks[$e] = ((.hooks[$e] // []) | keep) + [entry])
' "$f" >"$tmp"
chmod 600 "$tmp"
mv "$tmp" "$f"
CLAUDE

echo "== board: tailscale serve"
if tailscale status --json 2>/dev/null | jq -e '.BackendState=="Running"' >/dev/null 2>&1; then
  tailscale serve --bg --https=443 "http://127.0.0.1:$PORT"
else
  echo "Tailscale is not up yet: after 'sudo tailscale up' run: sudo tailscale serve --bg --https=443 http://127.0.0.1:$PORT"
fi
