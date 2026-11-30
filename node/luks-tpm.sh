#!/usr/bin/env bash
# Laptop profile, run once by the owner after install: unlock the LUKS disk with the TPM so a reboot
# needs no one at the keyboard. The passphrase keyslot stays as the fallback. Run as root. Safe to run again.
# Sealed to PCR 7 (Secure Boot state and keys): survives kernel and initramfs updates; breaks (falls back to
# the passphrase) if Secure Boot is turned off or its keys change. Not sealed to PCR 0-4, which change on updates.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive

if [ ! -e /dev/tpmrm0 ]; then
  echo "no TPM 2.0 device (/dev/tpmrm0): nothing to do, the disk keeps its passphrase"
  exit 0
fi

dev="$(blkid -t TYPE=crypto_LUKS -o device | head -n1)"
[ -n "$dev" ] || { echo "no LUKS device found" >&2; exit 1; }

echo "== tpm: packages"
# Ubuntu 26.04 builds its initramfs with dracut, whose systemd modules read the TPM token.
apt-get -o DPkg::Lock::Timeout=600 install -y tpm2-tools dracut

echo "== tpm: enroll $dev (asks for the current disk passphrase)"
if systemd-cryptenroll "$dev" | grep -qw tpm2; then
  echo "already enrolled"
else
  systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7 "$dev"
fi

echo "== tpm: crypttab and initramfs"
if ! grep -q 'tpm2-device=auto' /etc/crypttab; then
  # 4th field is the options list; add ours to every LUKS line
  awk '/^[[:space:]]*#/ || NF < 2 { print; next }
       { if (NF < 3) $3 = "none"; $4 = ($4 == "" ? "tpm2-device=auto" : $4 ",tpm2-device=auto"); print }' \
    /etc/crypttab >/etc/crypttab.new
  install -m 0644 /etc/crypttab.new /etc/crypttab
  rm -f /etc/crypttab.new
fi
install -d /etc/dracut.conf.d
echo 'add_dracutmodules+=" tpm2-tss systemd-cryptsetup "' >/etc/dracut.conf.d/99-claude-node-tpm.conf
dracut --regenerate-all --force
echo "done: reboot once; the disk should unlock without the passphrase"
