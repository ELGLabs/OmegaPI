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
cat >etc/dpkg/dpkg.cfg.d/90-omega <<'DPKG'
path-exclude=/usr/share/man/*
path-exclude=/usr/share/locale/*
path-exclude=/usr/share/info/*
path-exclude=/usr/share/doc/*/changelog*.gz
DPKG
# Keep the compressed RAM fallback below its 64 MiB limit. Keep copyright,
# licence and example files. The source kit includes the full Debian sources.
find usr/share/doc -name 'changelog*.gz' -delete
sed -i -E '/^[1-6]:/s/^/#/' etc/inittab
echo 'T0:2345:respawn:/sbin/agetty -L --noclear --skip-login --login-program /usr/local/sbin/omega-console 115200 ttyS0 vt100' >> etc/inittab
install -m755 /work/src/console usr/local/sbin/omega-console
install -m755 /work/src/omega_usb.py usr/local/sbin/omega-usb
install -m755 /work/src/omega-usb-watch usr/local/sbin/
mkdir -p mnt
echo 'OU:2345:respawn:/usr/local/sbin/omega-usb-watch >/run/omega-usb.log 2>&1' >>etc/inittab
install -m755 /work/src/rc.local etc/rc.local
install -m755 /work/src/omega-first-boot /work/src/omega-memory /work/src/omega-mdns usr/local/sbin/
test -x usr/sbin/mkswap && test -x usr/sbin/swapon
install -m644 /work/src/avahi-daemon.conf etc/avahi/avahi-daemon.conf
install -m644 /work/src/omegapi.service etc/avahi/services/omegapi.service
# The factory RTC may be missing. Keep the stock Debian time pool and
# start only a client. The local chronyc socket works without a UDP listener.
cat >etc/chrony/conf.d/omegapi.conf <<'TIME'
port 0
cmdport 0
TIME
grep -qx 'confdir /etc/chrony/conf.d' etc/chrony/chrony.conf
compgen -G 'etc/rc2.d/S*chrony' >/dev/null
# Local sensor and automation clients can exchange messages without an uplink.
cat >etc/mosquitto/conf.d/omegapi.conf <<'MQTT'
listener 1883 127.0.0.1
allow_anonymous true
MQTT
# The Bookworm init script creates a root-owned pidfile before Mosquitto
# drops privileges. Let the broker write its own pidfile in /run. Debian
# requires another process match when a non-root user owns the pidfile.
# Match the executable and service account on stop, reload and both restarts.
sed -i -e '/^  start)/a\    install -d -m755 -o mosquitto -g mosquitto /run/mosquitto' \
    -e 's/--make-pidfile //g' \
    -e '/start-stop-daemon --stop /s/--stop /--stop --exec "${DAEMON}" --user mosquitto /' \
    etc/init.d/mosquitto
grep -q 'install -d .* /run/mosquitto' etc/init.d/mosquitto
test "$(grep -c 'start-stop-daemon --stop --exec "${DAEMON}" --user mosquitto .*--pidfile' etc/init.d/mosquitto)" -eq 4
sh -n etc/init.d/mosquitto
install -m644 /work/src/sshd_config etc/ssh/sshd_config
# The Debian postinst ran inside the disposable bootstrap VM. Never ship
# keys or random state from that machine, including its public host keys.
rm -f etc/ssh/ssh_host_* var/lib/urandom/random-seed var/lib/systemd/random-seed var/lib/dbus/machine-id
touch etc/omegapi-first-login
compgen -G 'etc/rc2.d/S*rc.local' >/dev/null
install -m755 /work/src/omega-selftest usr/local/sbin/omega-selftest
site=usr/lib/python3/dist-packages
bash /work/scripts/console-files.sh "$root"
ln -s /usr/lib/python3/dist-packages/omegapi_hw.py usr/local/sbin/omega
install -d "$site/OmegaExpansion"
install -m644 /work/src/OmegaExpansion/*.py "$site/OmegaExpansion/"
for alias in gpioctl fast-gpio omega2-ctrl arduino-dock; do
    ln -s omega "usr/local/sbin/$alias"
done
install -m644 /work/src/avrdude-omega.conf etc/avrdude-omega.conf
mkdir -p usr/lib/firmware usr/share/doc/omegapi
install -m644 /work/build/firmware/mt7628_e{1,2}.bin usr/lib/firmware/
install -m644 /work/build/firmware/LICENSE usr/share/doc/omegapi/LICENSE.ralink
for file in regulatory.db regulatory.db.p7s; do
    cp "usr/lib/firmware/$file-upstream" "/work/build/firmware/$file"
    ln -sfn "/lib/firmware/$file-upstream" "etc/alternatives/$file"
done
# Start the daemons together, after provisioning and assigning ap0.
for script in etc/rc[2345].d/S*{hostapd,dnsmasq,ssh,avahi-daemon}; do
    if [[ -L "$script" ]]; then unlink "$script"; fi
done
# A udev persistent interface rule is unnecessary with this built-in DT.
mkdir -p etc/udev/rules.d
ln -sfn /dev/null etc/udev/rules.d/80-net-setup-link.rules
printf '%s\n' 'export PYTHONDONTWRITEBYTECODE=1' >etc/profile.d/omega.sh
test -x usr/bin/python3
test -e usr/bin/avrdude
test -e usr/sbin/hostapd
test -e usr/bin/gpioinfo
printf 'Debian 12 mipsel for Onion Omega2S series\n' >etc/omegapi-release
: >etc/machine-id
# A fresh board provisions its own password hash and host key at boot.
test -x usr/sbin/sshd
test -x usr/bin/ssh-keygen
if compgen -G 'etc/ssh/ssh_host_*' >/dev/null; then exit 1; fi
awk -F: '$1=="root" && $2=="*"{ok=1} END{exit !ok}' etc/shadow
touch -r etc/debian_version etc/omegapi-release
dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' >/work/out/packages.tsv
dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${source:Package}\t${source:Version}\n' | LC_ALL=C sort -u >/work/out/source-packages.tsv
tar --numeric-owner --xattrs --acls -C "$root" -cf - . | xz -T2 -4 -c > /work/out/debian12-mipsel.tar.xz
mksquashfs "$root" /work/out/debian12-mipsel.sqfs -comp xz -b 256K -Xdict-size 256K -noappend -processors 5 -no-progress -no-exports
cd /work/out
sha256sum debian12-mipsel.sqfs >rootfs.sha256
ls -lh debian12-mipsel.sqfs
