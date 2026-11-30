# Hosting apps on a node (optional)

Run your own apps and their Postgres databases on a node, with no CPU-hour or row limits. Needs 8 GB RAM or more and Tailscale up. Plan and reasons: [#31](../../issues/31).

- **Coolify** builds and deploys from GitHub (like Vercel) and runs Postgres. Its dashboard, and ports 8000, 6001 and 6002, listen on the Tailscale IP only.
- **Ports 80 and 443 are closed to the network in code.** The Coolify proxy binds them to `127.0.0.1` (its compose file is written before Coolify first starts it), and a systemd service `docker-ports-guard` adds `DOCKER-USER` rules at boot that drop outside traffic to container ports 80 and 443 unless it arrives on `lo` or `tailscale0`. The rules survive the Coolify UI rewriting the proxy file. Do not change the proxy ports to a public address.
- **Cloudflare Tunnel** (`cloudflared`) carries public pages out. No port is opened on the router; the home IP stays hidden.
- The GitHub runners are capped at 6 GB of RAM (`node/runners-slice.conf`, installed by `node/runner.sh`), so CI cannot starve the apps.

## Install

    sudo tailscale up
    sudo /opt/claude-node/node/install.sh --hosting

Or run `sudo /opt/claude-node/node/hosting.sh` alone on an installed node. Safe to run again. Coolify is pinned (`COOLIFY_VERSION` in `node/hosting.sh`) and auto-update is off; to upgrade, read the release notes, change the number and run the script again (it upgrades a running Coolify when the version differs).

## One-time owner steps

1. **Cloudflare tunnel token.** In the Cloudflare dashboard go to Zero Trust, Networks, Tunnels, create a tunnel, and copy its token. On the node, as root, paste it into a file only root can read, then start the service:

       sudo install -d -m 0700 /etc/cloudflared
       sudo bash -c 'umask 077; read -rs t && printf %s "$t" > /etc/cloudflared/token'
       sudo systemctl restart cloudflared
       systemctl is-active cloudflared        # active

   In the tunnel's Public Hostname tab route `*.<your domain>` to `http://localhost:80` (the Coolify proxy). The token is never stored in this repo.
2. **Coolify admin account.** Open `http://<tailscale-ip>:8000` from a machine on your tailnet and create the admin account first (the first visitor becomes admin; the page is not reachable from outside the tailnet).
3. **Metrics off.** `hosting.sh` turns metrics and telemetry off. If it printed a warning: Servers, localhost, Sentinel off; Settings, Advanced, tick Do Not Track.
4. **Backups to R2.** In Cloudflare create an R2 bucket (for example `laptop-backups`) and an API token with Object Read and Write on it. In Coolify go to S3 Storages, add the bucket with the endpoint `https://<account-id>.r2.cloudflarestorage.com` and the keys, and press Validate. The keys live in Coolify on the node's disk only.

## Add an app

1. Coolify, Projects, new project, new resource, pick the GitHub repo (connect the GitHub App once), set the branch and build pack.
2. Set a memory limit on the app (Resources, Limits) so one app cannot starve the rest.
3. Domains: `https://<app>.<your domain>`. Add the same hostname as a public hostname on the tunnel (or use the wildcard).
4. Deploy. Pushes to the branch deploy again by themselves.
5. Databases: new resource, PostgreSQL. Keep **Make it publicly available** off; the app reaches it over Coolify's Docker network by its internal URL.

## Backups

Coolify's scheduled backup runs `pg_dump` for each database and uploads it to the R2 bucket from step 4 above (database page, Backups, Add, pick the S3 storage, a schedule such as `0 3 * * *`, and a retention). Coolify sends a notification when a backup fails (set one up under Notifications).

## Restore

1. Coolify, the database, Backups, the backup, pick the file in R2 and download it (or fetch it with the R2 dashboard).
2. Create a fresh PostgreSQL resource (a new container; never restore over the live one first).
3. Restore into it from a machine on the tailnet, or run the restore in the container's Terminal tab:

       pg_restore --clean --no-owner -U <user> -d <db> <file>.dmp

4. Point the app at the new database, check it, then retire the old one.

Rehearse this once before you move real data onto the node.

## Check it yourself

    ss -ltn      # only SSH (22) may listen on all interfaces; Coolify ports show the Tailscale IP, the proxy 127.0.0.1
    sudo iptables -S DOCKER-USER   # DROP rules for ports 80 and 443 (tcp and udp)
    systemctl is-active cloudflared
