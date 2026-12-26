#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Create a filesystem image in a NEW directory. No block devices, mounts or
# writes to a real card. Run in the build container or as root on Debian.
set -euo pipefail
cd "$(dirname "$0")/.."
case ${1:-} in
    USB|SD2) kind=$1 ;;
    *) echo "Usage: $0 {USB|SD2} [size in MiB]" >&2; exit 2 ;;
esac
size=${2:-1024}
[[ $# -le 2 && $size =~ ^[1-9][0-9]{2,4}$ && $size -ge 512 && $size -le 32768 ]] ||
    { echo 'Expected 512..32768 MiB' >&2; exit 2; }
test "$(id -u)" = 0 || { echo 'Use the build container to preserve ownership.' >&2; exit 2; }
umask 077
python3 scripts/check-artifacts.py
grep -qE '^[a-f0-9]{64}  debian12-mipsel[.]tar[.]xz$' out/SHA256SUMS
id=$(cut -c1-16 out/rootfs.sha256)
[[ $id =~ ^[0-9a-f]{16}$ ]]
name="debian12-$id.sqfs"
uuid=$(python3 -c 'import uuid; print(uuid.uuid4())')
root=$(mktemp -d)
trap 'rm -r -- "$root"' EXIT
tar --numeric-owner --xattrs --acls -C "$root" -xpf out/debian12-mipsel.tar.xz
test -x "$root/usr/sbin/init"
[[ ! -e "$root/etc/omegapi-root" && ! -L "$root/etc/omegapi-root" ]]
if [[ -x "$root/usr/local/sbin/omega-first-boot" ]]; then
    test -f "$root/etc/omegapi-first-login"
    test -x "$root/usr/sbin/sshd"
    if compgen -G "$root/etc/ssh/ssh_host_*" >/dev/null; then exit 1; fi
else
    # The archived v0.1.0 and v0.2.0 kits set a password on UART only.
    grep -q 'omegapi-first-login' "$root/usr/local/sbin/omega-console"
    [[ ! -e "$root/etc/omegapi-first-login" && ! -L "$root/etc/omegapi-first-login" ]]
    touch "$root/etc/omegapi-first-login"
fi
printf 'OmegaPI-Root-v1 %s\n' "$name" >"$root/etc/omegapi-root"
# Re-mount the real root read-only on shutdown. No automatic fsck in the
# initramfs, and the carrier is never remounted here.
printf 'UUID=%s / ext4 defaults,noatime,errors=remount-ro 0 0\n' "$uuid" >"$root/etc/fstab"
result=build/disk-"$id"-"$kind"
mkdir -p build
mkdir "$result"
file="$result/debian.ext4"
truncate -s "${size}M" "$file"
test -f "$file" && test ! -L "$file"
mkfs.ext4 -q -m1 -U "$uuid" -L OmegaPI -d "$root" "$file"
e2fsck -fn "$file"
printf '%s %s\n' "$kind" "$uuid" >"$result/$name.root"
(cd "$result" && sha256sum debian.ext4 "$name.root" > SHA256SUMS)
if [[ -n "${DISK_OWNER:-}" ]]; then
    [[ "$DISK_OWNER" =~ ^[0-9]+:[0-9]+$ ]]
    chown "$DISK_OWNER" "$file" "$result/$name.root" "$result/SHA256SUMS" "$result"
fi
echo "New files under $result. No physical disk has been modified."
