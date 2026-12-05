# Laptop: Kubuntu desktop with the board as its desktop

A normal Linux laptop (stock Ubuntu Server 26.04, **26.04 or newer only**: older releases have no `krdp` and Plasma 6 on Wayland, so `install.sh --profile laptop` stops there with an error, plus the stock `kubuntu-desktop` package, Plasma on Wayland). Apps install from Discover (apt, Snap, Flatpak with Flathub) and open in their own windows on top of the needs-you board, which is the desktop. Remote Control, Tailscale, the board and Docker run as on any node. x86_64, 4 GB+ RAM. **The whole disk is wiped; back up first.**

## Install

1. Write the stock Ubuntu Server 26.04 live-server ISO to a stick (see [usb-autoinstall.md](usb-autoinstall.md)).
2. On a second FAT stick labelled `CIDATA`, copy `autoinstall/user-data-laptop` as `user-data` and `autoinstall/meta-data` as `meta-data`. In `user-data`, replace `REPLACE-WITH-YOUR-PUBLIC-KEY` with your SSH public key and `REPLACE-WITH-LUKS-PASSPHRASE` with a disk passphrase. Neither goes back into the repo. The installer refuses to start while either placeholder is still in the file.
3. Boot the laptop from stick 1 with both sticks in, answer `yes` to the wipe question, and type the login password for user `claude` when the installer asks (it is also the unlock password of the lock screen).
4. Reboot, remove the sticks. Every boot asks for the disk passphrase until step 7.
5. First boot runs `install.sh --profile laptop` (a few minutes). Log out and in once afterwards so the board window and its KWin rule load.
6. Clean up: wipe the `CIDATA` stick (it holds the passphrase in clear text), then change the passphrase, because the installer keeps a copy of its config on the disk: `sudo cryptsetup luksChangeKey $(sudo blkid -t TYPE=crypto_LUKS -o device)`. The first-boot run deletes `/var/log/installer/autoinstall-user-data`; other installer logs were not checked for the passphrase, which is why it is rotated.
7. Optional, unlock by TPM (below).

## What you see

- The board fills the screen as the desktop: no frame, not in the taskbar, Alt+Tab or pager, always below other windows. It runs in its own Chrome profile with no sign-ins, so Claude in Chrome stays blocked as on every node (#28).
- Power-on logs `claude` in by itself and the session locks as it starts (`LockOnStart` in `/etc/xdg/kscreenlockerrc`, plus a login-lock autostart entry; the first boot also runs `loginctl lock-sessions` on the session that was already open). The VM check asserts the session reports `LockedHint=yes`.
- Closing the lid locks the screen on AC (Remote Control and Docker keep running) and suspends on battery.
- Remote take-over (KRdp, unit `app-org.kde.krdpserver.service`, checked in KRdp's README): System Settings > Security & Privacy > Remote Desktop > set a username and password, switch it on, then connect with an RDP client over Tailscale only (it is not opened in the firewall; nothing listens until you enable it). It shows the live session or its lock screen. Whether the first connection asks for a local approval (screen-sharing portal) is not documented in the README: if it does, approve it once at the laptop while you are there. If the unit is missing the install prints a warning.

## Disk encryption: passphrase at install, TPM unlock after

Ubuntu's autoinstall reference documents TPM-backed encryption only as the `hybrid` layout with `encrypted: yes` (https://canonical-subiquity.readthedocs-hosted.com/en/latest/reference/autoinstall-reference.html, "Supported layouts"), not for a Server ISO. So the install uses the documented `lvm` layout with a LUKS passphrase, and TPM unlock is a post-install step you run once:

```
sudo /opt/claude-node/node/luks-tpm.sh
```

It enrolls the TPM with `systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7` (asks for the disk passphrase once), adds `tpm2-device=auto` to `/etc/crypttab`, and rebuilds the dracut initramfs with the `tpm2-tss` and `systemd-cryptsetup` modules (Ubuntu 26.04 uses dracut). The passphrase keyslot stays as the fallback. PCR 7 is the Secure Boot state: it survives kernel and initramfs updates, but if Secure Boot is switched off or its keys change, the TPM refuses and boot asks for the passphrase again; run the script again after fixing that. It prints a message and does nothing when there is no TPM (as in CI, which therefore cannot test the enroll step). Unverified on the real laptop.

## Notes

- `claude` has a password and is in the `sudo` group here (the installer's identity user); on server nodes it is password-locked.
- Docker CE comes from Docker's apt repo (`node/docker.sh`, skipped when Docker CE is already installed). Docker's published ports bypass ufw, so publish only what you mean to (hosting nodes get a guard for this: `node/docker-ports-guard.sh`).
- Lid and power values (`LidAction` 32 lock, 1 sleep) come from PowerDevil's `PowerButtonAction` enum (invent.kde.org/plasma/powerdevil, `powerdevilenums.h`).
- The KWin rule matches the window class `claude-node-board` (substring). Chrome on Wayland takes its app_id from `--class`; that was not seen live. If the board shows up as a normal window, read its real class: System Settings > Window Management > Window Rules > Add New > Detect Window Properties, and put that value in `~/.config/kwinrulesrc`.
- Not yet verified on the real laptop: the lid action, the KWin rule, KRdp (including any first-connection approval), the TPM enroll, Wi-Fi through NetworkManager (`/etc/netplan/01-network-manager-all.yaml`).
