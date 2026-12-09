# Add a node

A node is a plain Ubuntu Server LTS box (arm64 or x86_64, at least 4 GB RAM) set up for Claude Code. Raspberry Pi and other Debian-family boxes work too.

## 1. Install

**a) New cloud VM.** Copy `cloud-init/user-data.yaml`, replace `REPLACE-WITH-YOUR-PUBLIC-KEY` with your SSH public key, and paste it as the user-data when you create the VM. At first boot it clones this repo to `/opt/claude-node` and runs the installer. No secrets go in it.

**b) Existing box.** Over SSH:

```
sudo git clone --depth 1 https://github.com/MehdiMamas/claude-node /opt/claude-node && sudo /opt/claude-node/node/install.sh
```

Running the installer again is safe.

## 2. One-time sign-ins (need your hands)

1. `sudo tailscale up`, open the printed URL, approve the node.
2. From your own machine run `ssh <admin>@<node-name>` over Tailscale. Only when that works, run `sudo /opt/claude-node/node/install.sh --close-public-ssh`. Public SSH closes. (The script refuses if Tailscale is not running. If you ever lock yourself out of a cloud VM, use the provider's serial console; on Oracle Cloud that is the OCI serial console connection.)
   Later runs of `install.sh` keep it closed (marker `/etc/claude-node/public-ssh-closed`; delete it and re-run to open 22 again).
3. `sudo -iu claude`, then `claude auth login` (open the URL, paste the code). Then `cd ~/rc && claude remote-control --spawn same-dir --permission-mode bypassPermissions`, answer every prompt with y, press Ctrl+C (this run only accepts the first-run prompts). Then `exit`, then `sudo systemctl --user -M claude@ start claude-remote-control`.

## Updating a node

Updates are pulled by hand, never on a timer (decided 2026-12-08). From your own machine, over Tailscale:

```sh
ssh <admin>@<node-name> 'sudo git -C /opt/claude-node pull --ff-only && sudo /opt/claude-node/node/install.sh'
```

`install.sh` is safe to re-run: it converges to the same state and keeps choices such as closed public SSH.

## What you see when it worked

- The node appears in the Tailscale admin list.
- The node name appears in claude.ai/code.

## Note on Claude sign-in

Sign in fresh on each node. Do not copy `.credentials.json` from another machine: the same login refreshing on two machines can sign one of them out. This is not confirmed in Anthropic's docs, so the safe path is used.

## Chrome and VNC

The installer also sets up a small virtual screen with a real, signed-in Google Chrome (it receives the owner's sign-ins through chrome-session-sync): units `xvnc`, `openbox`, `keyring` and `chrome` for the `claude` user, with Chrome from Google's apt repo. Xvnc listens on 127.0.0.1:5901 only. Claude in Chrome is blocked there by Chrome policy (`/etc/opt/chrome/policies/managed/claude-node.json`) and Remote Control runs without `--chrome`: that Chrome holds every synced sign-in, and with the extension on any Claude session of the account could be routed to it. Delete the file and restart the `chrome` unit to allow it again. The VNC and keyring passwords are created once and never printed.

After the sign-ins above, sign in to Chrome once:

1. `sudo -iu claude`, then `vncpasswd` to set a VNC password you know.
2. From your machine: `ssh -L 5901:localhost:5901 <admin>@<node-name>`, then open a VNC app on `localhost:5901`.
3. In Chrome, sign in to Google and turn on sync.

## Needs-you board

One small page per node that lists the Claude sessions waiting for you (a permission prompt, a question) and the ones running or idle. The `claude-board` user unit runs `python3` (standard library only) on 127.0.0.1:8790; Claude Code http hooks in the `claude` user's `~/.claude/settings.json` post to it, and `claude agents --json` is polled as a second source. The installer merges the hooks in and keeps your other settings.

After `sudo tailscale up`, publish it on the tailnet only (the installer does this when Tailscale is already up):

1. `sudo tailscale serve --bg --https=443 http://127.0.0.1:8790`
2. Open `https://<node-name>.<tailnet>.ts.net` from a device on your tailnet. You should see "Needs you" and a list of sessions.

The hook endpoint refuses requests that come through Tailscale Serve, so only the node itself can post events.

### See other nodes on one board

List the other nodes' board URLs in `/etc/claude-node/peers` (root-owned, created by the installer, never overwritten), one per line:

```
https://pi.<tailnet>.ts.net
# https://oracle.<tailnet>.ts.net
```

Only `http://` and `https://` URLs count; blank lines and `#` comments are ignored. The board re-reads the file every 10 s, so no restart is needed. Each peer's `/api/sessions` is fetched from the node itself (5 s timeout) and shown as its own group with an online or "unreachable" pill. A peer that lists this node back is fine: `/api/sessions` only ever shows one node.

`/api/nodes` re-serves every peer's sessions to anyone who can open this node's board, so list only peers whose viewers are the same people.
