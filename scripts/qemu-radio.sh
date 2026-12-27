#!/bin/bash
# Add the Omega, a client and an upstream router to the test-only initrd.
# No real radio, external packet interface or host kernel module is used.
set -euo pipefail
cd /work
t=$(mktemp -d)
mkdir -p "$t"/{modules,ramfs}
tar -C "$t/modules" -xf build/malta-modules.tar
cd "$t/ramfs"
gzip -dc /work/build/test-initrd.gz | cpio -idm --no-absolute-filenames --quiet
k=$(ls "$t/modules/lib/modules")
depmod -b "$t/modules" "$k"
for module in nf_tables nft_ct nft_chain_nat nft_nat nft_masq ctr ecb ghash_generic ccm cmac gcm mac80211_hwsim veth ehci_pci usb_storage; do
    modprobe -d "$t/modules" -S "$k" --show-depends "$module"
done | awk '/^insmod / && !seen[$2]++ {print $2}' >"$t/radio"
sed -i '/^exec \/early-init/d' init
mkdir -p lib/firmware
cp /work/build/firmware/regulatory.db* lib/firmware/
while read -r path; do
    name=$(basename "$path")
    # The boot initrd has already loaded dependencies such as crc32c_generic.
    if [[ -f lib/$name ]]; then continue; fi
    cp "$path" lib/
    opts=
    if [[ $name = mac80211_hwsim.ko ]]; then opts="radios=3"; fi
    echo "insmod /lib/$name $opts || echo RADIO-ERROR-$name" >>init
done <"$t/radio"
echo 'exec /early-init' >>init
chmod +x init
find . -print0 | cpio --null -o --format=newc --quiet | gzip -1 >/work/build/radio-initrd.gz
