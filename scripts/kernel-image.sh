#!/bin/bash
set -euo pipefail
export ARCH=mips CROSS_COMPILE=mipsel-linux-gnu-
cd /linux
python3 /work/scripts/mkpayload.py
bash /work/scripts/nolibc.sh /work/build/early-init /work/src/init.c
cat > early.list <<'LIST'
dir /dev 0755 0 0
nod /dev/console 0600 0 0 c 5 1
dir /proc 0555 0 0
dir /sys 0555 0 0
dir /sd 0700 0 0
dir /ram 0700 0 0
dir /rx 0700 0 0
dir /base 0755 0 0
dir /newroot 0755 0 0
file /init /work/build/early-init 0755 0 0
dir /lib 0755 0 0
dir /lib/firmware 0755 0 0
file /lib/firmware/mt7628_e1.bin /work/build/firmware/mt7628_e1.bin 0644 0 0
file /lib/firmware/mt7628_e2.bin /work/build/firmware/mt7628_e2.bin 0644 0 0
file /lib/firmware/LICENSE.ralink /work/build/firmware/LICENSE 0644 0 0
LIST
# cfg80211 can request the regulatory database before switch_root.
for file in regulatory.db regulatory.db.p7s; do
    if [[ -s /work/build/firmware/$file ]]; then
        echo "file /lib/firmware/$file /work/build/firmware/$file 0644 0 0" >>early.list
    fi
done
bash /work/scripts/prepare-mmc.sh
bash /work/scripts/prepare-hardware.sh
bash /work/scripts/configure-kernel.sh
make -j"${JOBS:-7}" vmlinux.bin
entry=$(mipsel-linux-gnu-readelf -h vmlinux | awk '/Entry point address/ {print $4}')
load=$(mipsel-linux-gnu-nm -n vmlinux | awk '$3=="_text"{print "0x"substr($1,length($1)-7)}')
test "$load" = 0x80000000
test "$((entry))" -gt "$((load))"
test "$((entry))" -lt "$((load+0x1000000))"
mipsel-linux-gnu-size vmlinux
cp arch/mips/boot/dts/ralink/omega2p.dtb /work/out/omega2s-128.dtb
cp arch/mips/boot/vmlinux.bin /work/build/omega-linux.bin
python3 - <<'PY'
import lzma,struct,pathlib
raw=pathlib.Path('/work/build/omega-linux.bin').read_bytes()
assert 2000000<len(raw)<16*1024*1024
enc=lzma.compress(raw,format=lzma.FORMAT_ALONE,
    filters=[dict(id=lzma.FILTER_LZMA1,dict_size=1<<23,lc=3,lp=0,pb=2,preset=7)])
# Onion's legacy U-Boot rejects the streaming LZMA size (all FF).
enc=enc[:5]+struct.pack('<Q',len(raw))+enc[13:]
assert lzma.decompress(enc,format=lzma.FORMAT_ALONE)==raw
pathlib.Path('/work/build/omega-linux.lzma').write_bytes(enc)
PY
id=$(cut -c1-16 /work/out/rootfs.sha256)
bytes=$(stat -c %s /work/out/debian12-mipsel.sqfs)
test "$((bytes % 4096))" -eq 0
name=$(printf 'OmegaPI-%s-%06x' "$id" "$((bytes / 4096))")
mkimage -A mips -O linux -T kernel -C lzma -a "$load" -e "$entry" -n "$name" \
    -d /work/build/omega-linux.lzma /work/out/omega2s-7.4-ram.uImage
cd /work/out
sha256sum debian12-mipsel.sqfs omega2s-7.4-ram.uImage omega2s-128.dtb linux-7.4-omega.config packages.tsv >SHA256SUMS
