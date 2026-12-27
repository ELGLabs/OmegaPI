#!/bin/bash
set -euo pipefail
cd /work
export DEBIAN_FRONTEND=noninteractive
mirror=${DEBIAN_MIRROR:-https://deb.debian.org/debian}
out=/work/build
temp=$(mktemp -d /var/tmp/omegapi.XXXXXXXX)
cd "$temp"
chown _apt "$temp"
kernel=$(apt-cache depends linux-image-4kc-malta:mipsel | awk '/Depends: linux-image-/{print $2;exit}')
apt-get -o Acquire::Retries=4 download "$kernel"
dpkg-deb -x linux-image-*.deb kernel
ls -l kernel/boot/
cp kernel/boot/vmlin*-* "$out/vmlinux-malta"
chmod 644 "$out/vmlinux-malta"
cp kernel/boot/config-* "$out/malta.config"
cat "$out/malta.config" | grep -E 'CONFIG_(EXT4_FS|BLK_DEV_SD|ATA_PIIX|SCSI|SCSI_MOD|ATA|IDE|BLK_DEV_INITRD|DEVTMPFS|VIRTIO_BLK|VIRTIO_PCI|SERIAL_8250|ATA_GENERIC|PCI|MODULE_COMPRESS|CPU_MIPS32_R2)='
tar -C kernel -cf "$out/malta-modules.tar" lib/modules
if [[ ${1:-} = --guest-only ]]; then exit 0; fi
debootstrap --arch=mipsel --foreign --variant=minbase --merged-usr --components=main \
  --include=sysvinit-core,sysvinit-utils,initscripts,ifupdown,iproute2,iputils-ping,isc-dhcp-client,netbase,procps,kmod,ca-certificates,less,nano,gzip,xz-utils,tzdata,gpiod,python3,python3-libgpiod,python3-smbus,python3-spidev,python3-serial,i2c-tools,avrdude,iw,wpasupplicant,hostapd,wireless-regdb,dnsmasq-base,usbutils,ethtool,rfkill,nftables,alsa-utils,picocom,udev,libgpiod2,psmisc,openssh-server,python3-tornado,python3-pampy,python3-six,python3-ptyprocess,cron,rsync,wget,bzip2,bc,fdisk,dbus,avahi-daemon,mosquitto,mosquitto-clients,libnfc-bin,chrony \
  --keyring=/usr/share/keyrings/debian-archive-keyring.gpg bookworm "$temp/rootfs" "$mirror"
du -sh rootfs
tar -C rootfs -cf "$out/first-stage.tar" .
