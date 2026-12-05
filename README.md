# claude-node

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/MehdiMamas/claude-node/badge)](https://scorecard.dev/viewer/?uri=github.com/MehdiMamas/claude-node)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17259/badge)](https://www.bestpractices.dev/projects/17259)

Turn a plain Linux box (Ubuntu Server, Raspberry Pi, a cloud VM, an old PC) into an always-on [Claude Code](https://docs.anthropic.com/en/docs/claude-code) node.

Status: in development; the plan is tracked in the [issues](../../issues).

## Why

A laptop sleeps, a phone is not a build machine, and a spare computer or free cloud VM sits idle. One cloud-init file that sets up the same node everywhere means you can reach Claude Code from your phone at any hour and have a place for CI and long jobs.

## Profiles: set up a node with no manual steps

Two ready-made files run `node/install.sh` (users, SSH by key, Tailscale, firewall, Claude Code, Remote Control unit, virtual screen with Chrome, needs-you board) on a fresh Ubuntu Server LTS box, amd64 or arm64. Neither holds a secret: the only thing you fill in is your SSH **public** key (`REPLACE-WITH-YOUR-PUBLIC-KEY`). The sign-ins (Tailscale, claude.ai, Google in Chrome) stay manual on purpose; they are listed in [docs/add-a-node.md](docs/add-a-node.md).

| Profile | For | How to use it |
|---|---|---|
| [`cloud-init/user-data.yaml`](cloud-init/user-data.yaml) | Cloud VMs (Oracle Always Free ARM, any provider), Raspberry Pi, any image with cloud-init | Put your key in, paste it as the VM's user-data. Pi: copy it over `user-data` on the boot partition, see [docs/raspberry-pi.md](docs/raspberry-pi.md). |
| [`autoinstall/`](autoinstall) (`user-data` + `meta-data`) | Spare PC from a USB stick (wipes the disk) | Put your key in `user-data`, copy both files to a FAT stick labelled `CIDATA`, boot the stock Ubuntu Server ISO with it, see [docs/usb-autoinstall.md](docs/usb-autoinstall.md). |
| [`autoinstall/user-data-laptop`](autoinstall/user-data-laptop) | A laptop as a Kubuntu desktop with the board as its desktop (wipes the disk, LUKS) | See [docs/laptop.md](docs/laptop.md). |
| Existing box | Anything running Ubuntu/Debian | `sudo git clone --depth 1 https://github.com/MehdiMamas/claude-node /opt/claude-node && sudo /opt/claude-node/node/install.sh` |

CI checks both profiles with `cloud-init schema`, fails if a placeholder is missing or a secret-looking value appears, boots the cloud-init profile in a fresh Ubuntu container (LXD), runs the installer twice on amd64 and arm64, and installs the USB profile in a QEMU VM (amd64).

## What a node will have

- Claude Code installed, with Remote Control kept alive by a systemd service that comes back by itself after a network drop.
- A self-hosted GitHub Actions runner for private repos.
- Tailscale for access, key-only SSH, no public ports.
- Memory limits on the systemd units so several sessions can share one small machine.

## Fleet: the owner's own tools every node uses

The owner's desktop (desktop-mehdi-1) is the source of truth; GitHub stays the fallback for working from anywhere (clone, push, done).

| Tool | What it does on the fleet |
|---|---|
| [claude-sync](https://github.com/MehdiMamas/claude-sync) / claude-sync-data | Same Claude settings, rules and memory on every machine. |
| [chrome-session-sync](https://github.com/MehdiMamas/chrome-session-sync) | Nodes open the owner's sites already signed in; the hub runs on the desktop, nodes receive. Plan: [#26](../../issues/26). |
| [pc-projects](https://github.com/MehdiMamas/pc-projects) | The desktop's Projects folder shared over Tailscale (SMB), so the laptop and Mac edit on the desktop instead of keeping their own copies. |

## Roadmap

Work runs in parallel lanes; a step waits only for what it needs.

Start together:
- [Remote Control kept alive](../../issues/2) (systemd user unit)
- [Installer + cloud-init for Ubuntu Server LTS](../../issues/1) (arm64 and x86_64)
- [Self-hosted CI runner](../../issues/3) (private repos only)

After the installer is merged, together:
- [First node on Oracle Always Free](../../issues/4) (also waits for Oracle capacity)
- [Raspberry Pi 4/5](../../issues/6), guide: [docs/raspberry-pi.md](docs/raspberry-pi.md)
- [USB autoinstall for spare PCs](../../issues/5)

## Contributing

Contributions welcome, see CONTRIBUTING.md. MIT licensed.
