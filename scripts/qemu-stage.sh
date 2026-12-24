#!/bin/bash
set -euo pipefail
work=/work/build
t=$(mktemp -d)
mkdir "$t"/{root,modules,ramfs}
cd "$t"
tar -C root --numeric-owner -xf "$work/first-stage.tar"
python3 /work/scripts/trim-index.py
tar -C modules -xf "$work/malta-modules.tar"
mkdir -p ramfs/{bin,dev,proc,sys,target,lib} root/{proc,dev,sys,run,tmp}
cp /bin/busybox ramfs/bin/busybox
ln -s busybox ramfs/bin/sh
for mod in ata_piix crc32c_generic jbd2 mbcache crc16 ext4; do
    cp "$(find modules/lib/modules -name "$mod.ko" -print -quit)" ramfs/lib/
done
cp /work/src/qemu-init ramfs/init
chmod +x ramfs/init
cp /work/src/second-stage root/second-stage
chmod +x root/second-stage
(cd ramfs; find . -print0 | cpio --null -o --format=newc --quiet | gzip -1) > "$work/stage-initrd.gz"
# Only format new, regular image files in a fresh build directory.
for disk in "$work/stage.ext4" "$work/export.ext4"; do
    if [[ -e "$disk" || -L "$disk" ]]; then echo "Refusing to overwrite $disk" >&2; exit 1; fi
done
truncate -s 640M "$work/export.ext4"
mkfs.ext4 -q -F -L export -m 0 "$work/export.ext4"
truncate -s 1200M "$work/stage.ext4"
mkfs.ext4 -q -F -L stage -m 0 -d root "$work/stage.ext4"
