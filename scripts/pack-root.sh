#!/bin/bash
set -euo pipefail
cd /work
root=$(mktemp -d)
tar --numeric-owner --acls --xattrs -C "$root" -xpf build/base.tar
cd "$root"
test -x usr/sbin/init
test -x usr/bin/dpkg
test -x usr/bin/bash
grep -q '^12\.' etc/debian_version
mkdir -p run proc sys dev tmp etc/network/interfaces.d var/lib/apt/lists/partial usr/local/sbin
chmod 1777 tmp
ln -sfn /proc/self/mounts etc/mtab
ln -sfn /usr/share/zoneinfo/Asia/Ho_Chi_Minh etc/localtime
echo Asia/Ho_Chi_Minh >etc/timezone
echo omegapi >etc/hostname
printf '127.0.0.1 localhost\n127.0.1.1 omegapi\n::1 localhost ip6-localhost ip6-loopback\n' >etc/hosts
printf '# DNS is set by DHCP when a network interface is configured.\n' >etc/resolv.conf
printf 'auto lo\niface lo inet loopback\nsource-directory /etc/network/interfaces.d\n' >etc/network/interfaces
printf '# The initramfs mounts the root and the pseudo-filesystems.\n' >etc/fstab
cat >etc/apt/sources.list <<'APT'
deb http://deb.debian.org/debian bookworm main
APT
printf 'Acquire::Languages "none";\nAcquire::GzipIndexes "true";\n' >etc/apt/apt.conf.d/90-omega
printf 'path-exclude=/usr/share/man/*\npath-exclude=/usr/share/locale/*\npath-exclude=/usr/share/info/*\n' >etc/dpkg/dpkg.cfg.d/90-omega
sed -i -E '/^[1-6]:/s/^/#/' etc/inittab
echo 'T0:2345:respawn:/sbin/agetty -L --noclear --skip-login --login-program /usr/local/sbin/omega-console 115200 ttyS0 vt100' >> etc/inittab
install -m755 /work/src/console usr/local/sbin/omega-console
install -m755 /work/src/rc.local etc/rc.local
test -L etc/rc2.d/S02rc.local
printf 'Debian 12 mipsel for Onion Omega2S series\n' >etc/omegapi-release
: >etc/machine-id
# Keep the original root account locked. This image is console-only.
awk -F: '$1=="root" && $2~/^[!*]/{ok=1} END{exit !ok}' etc/shadow
touch -r etc/debian_version etc/omegapi-release
dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' >/work/out/packages.tsv
dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${source:Package}\t${source:Version}\n' | LC_ALL=C sort -u >/work/out/source-packages.tsv
tar --numeric-owner --xattrs --acls -C "$root" -cf - . | xz -T2 -4 -c > /work/out/debian12-mipsel.tar.xz
mksquashfs "$root" /work/out/debian12-mipsel.sqfs -comp xz -b 256K -Xdict-size 256K -noappend -processors 5 -no-progress -no-exports
cd /work/out
sha256sum debian12-mipsel.sqfs >rootfs.sha256
ls -lh debian12-mipsel.sqfs
