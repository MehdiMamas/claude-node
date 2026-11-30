# Laptop: Kubuntu desktop with the board as its desktop

A normal Linux laptop (stock Ubuntu Server 26.04 plus the stock `kubuntu-desktop` package, Plasma on Wayland). Apps install from Discover (apt, Snap, Flatpak with Flathub) and open in their own windows on top of the needs-you board, which is the desktop. Remote Control, Tailscale, the board and Docker run as on any node. x86_64, 4 GB+ RAM. **The whole disk is wiped; back up first.**

## Install

1. Write the stock Ubuntu Server 26.04 live-server ISO to a stick (see [usb-autoinstall.md](usb-autoinstall.md)).
2. On a second FAT stick labelled `CIDATA`, copy `autoinstall/user-data-laptop` as `user-data` and `autoinstall/meta-data` as `meta-data`. In `user-data`, replace `REPLACE-WITH-YOUR-PUBLIC-KEY` with your SSH public key and `REPLACE-WITH-LUKS-PASSPHRASE` with a disk passphrase. Neither goes back into the repo.
3. Boot the laptop from stick 1 with both sticks in, answer `yes` to the wipe question, and type the login password for user `claude` when the installer asks (it is also the unlock password of the lock screen).
4. Reboot, remove the sticks. Every boot asks for the disk passphrase.
5. First boot runs `install.sh --profile laptop` (a few minutes). Log out and in once afterwards so the board window and its KWin rule load.

## What you see

- The board fills the screen as the desktop: no frame, not in the taskbar, Alt+Tab or pager, always below other windows. It runs in its own Chrome profile with no sign-ins, so Claude in Chrome stays blocked as on every node (#28).
- Power-on logs `claude` in by itself and locks the screen at once.
- Closing the lid locks the screen on AC (Remote Control and Docker keep running) and suspends on battery.
- Remote take-over: System Settings > Remote Desktop > set a username and password once, then connect with an RDP client over Tailscale. It shows the live session (or the lock screen).

## Disk encryption: passphrase, not TPM

Ubuntu's autoinstall reference documents TPM-backed encryption only as the `hybrid` layout with `encrypted: yes` (https://canonical-subiquity.readthedocs-hosted.com/en/latest/reference/autoinstall-reference.html, "Supported layouts"). It does not say that works on a Server ISO, and our plan installs the desktop onto Server, so it is not supported here. The profile uses the documented `lvm` layout with a LUKS passphrase. Cost: after any reboot someone types the passphrase at boot, so remote reboots wait for you. Unlock-by-TPM later is a post-install step (`systemd-cryptenroll`), not part of this profile.

## Notes

- `claude` has a password and is in the `sudo` group here (the installer's identity user); on server nodes it is password-locked.
- Docker CE comes from Docker's apt repo (`node/docker.sh`, skipped when Docker CE is already installed). Published container ports bind to 127.0.0.1 by default; expose them with `tailscale serve`.
- Not yet verified on the real laptop: the lid action, the KWin rule on the Chrome window class, KRdp.
