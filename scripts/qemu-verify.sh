#!/bin/bash
set -euo pipefail
cd /work
t=$(mktemp -d)
mkdir -p "$t"/{fs/omegapi-bookworm,modules,ramfs}
name=$(sed -n 's/^#define PAYLOAD_FILE "\(.*\)"$/\1/p' build/payload.h)
[[ $name =~ ^debian12-[0-9a-f]{16}\.sqfs$ ]]
cp out/debian12-mipsel.sqfs "$t/fs/omegapi-bookworm/$name"
test ! -f build/qemu-ready.ext4 || mv build/qemu-ready.ext4 build/qemu-last.ext4
truncate -s 160M build/qemu-ready.ext4
mkfs.ext4 -q -m0 -F -d "$t/fs" build/qemu-ready.ext4
tar -C "$t/modules" -xf build/malta-modules.tar
cd "$t/ramfs"
mkdir -p bin dev sys proc ram base sd rx newroot lib
cp /bin/busybox bin/
ln -s busybox bin/sh
for mod in ata_piix crc32c_generic jbd2 mbcache crc16 ext4 loop overlay squashfs; do
    cp "$(find ../modules/lib/modules -name "$mod.ko" -print -quit)" lib/
done
sed 's|#define CARRIER "/dev/mmcblk0p1"|#define CARRIER "/dev/sda"|' /work/src/init.c >"$t/sim.c"
# The test VM attaches its optional data disk at the second IDE slot.
sed -i '1i#define USB_ROOT "/dev/sdb"' "$t/sim.c"
bash /work/scripts/nolibc.sh /work/build/qemu-init-test "$t/sim.c"
cp /work/build/qemu-init-test early-init
cat >init <<'INIT'
#!/bin/sh
export PATH=/bin
/bin/busybox --install -s /bin
for m in ata_piix crc32c_generic jbd2 mbcache crc16 ext4 loop overlay squashfs; do
    insmod /lib/$m.ko || echo "Failed $m"
done
exec /early-init
INIT
chmod +x init early-init
find . -print0 | cpio --null -o --format=newc --quiet | gzip -1 >/work/build/test-initrd.gz
# For a whole-card test, Malta sees both partitions on one IDE disk.
sed -e 's|/dev/mmcblk0p1|/dev/sda1|' -e '1i#define SD_ROOT "/dev/sda2"' \
    /work/src/init.c >"$t/card.c"
bash /work/scripts/nolibc.sh "$t/ramfs/early-init" "$t/card.c"
find . -print0 | cpio --null -o --format=newc --quiet | gzip -1 >/work/build/card-initrd.gz
