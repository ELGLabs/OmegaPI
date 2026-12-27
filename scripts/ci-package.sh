#!/bin/bash
# Only the explicitly selected files below can become Actions artifacts.
set -euo pipefail
cd "$(dirname "$0")/.."
workdir=${1:?pass the output directory from rebuild.sh}
[[ "$workdir" =~ ^build/rebuild\.[[:alnum:]]+$ && -d "$workdir/out" && ! -L "$workdir" ]]
[[ ! -e dist/sources && ! -e dist/images ]] || { echo "dist already exists" >&2; exit 1; }
mkdir -p dist/{sources,images}
files=(OmegaPI-console.tar.xz debian12-mipsel.sqfs debian12-mipsel.tar.xz omega2s-7.4-ram.uImage
       omega2s-128.dtb linux-7.4-omega.config uart-to-ram.bin sd-upload-rx
       rootfs.sha256 packages.tsv source-packages.tsv KERNEL_REVISION SHA256SUMS)
for file in "${files[@]}"; do
    test -s "$workdir/out/$file"
    cp "$workdir/out/$file" dist/images/
done
(cd dist/images && shasum -a 256 -c SHA256SUMS && xz -t debian12-mipsel.tar.xz)
id=$(cut -c1-16 dist/images/rootfs.sha256)
[[ "$id" =~ ^[a-f0-9]{16}$ ]]
disk="$workdir/build/disk-$id-USB"
(cd "$disk" && shasum -a 256 -c SHA256SUMS)
xz -T2 -4 -c "$disk/debian.ext4" >dist/images/debian-usb.ext4.xz
cp "$disk/debian12-$id.sqfs.root" dist/images/
(cd dist/images && xz -t debian-usb.ext4.xz &&
    shasum -a 256 debian-usb.ext4.xz "debian12-$id.sqfs.root" >>SHA256SUMS)
docker run --rm -v "$PWD/$workdir:/work" omegapi-linux:local bash scripts/source-bundle.sh
cmp scripts/linux.commit dist/images/KERNEL_REVISION
cmp dist/images/KERNEL_REVISION "$workdir/build/KERNEL_REVISION"
(cd "$workdir/build" && sha256sum -c linux-omegapi.tar.gz.sha256)
cp "$workdir/build/"{debian-sources.tar,linux-omegapi.tar.gz,KERNEL_REVISION} dist/sources/
git archive --format=tar.gz --prefix=OmegaPI/ --output=dist/sources/omegapi-source.tar.gz HEAD
for pin in console wifi-manager; do
    cmp "scripts/$pin.commit" "$workdir/build/$pin.commit"
done
cp "$workdir/build/"{Onion-Console.tar.gz,wifi-manager.tar.gz,console.commit,wifi-manager.commit} dist/sources/
cp dist/images/source-packages.tsv dist/sources/
git rev-parse HEAD >dist/images/REVISION
cp dist/images/REVISION dist/sources/
for dir in dist/images dist/sources; do
    cp LICENSE THIRD_PARTY.md "$dir/"
    cp "$workdir/build/firmware/LICENSE" "$dir/LICENSE.ralink"
done
(cd dist/images && shasum -a 256 REVISION LICENSE LICENSE.ralink THIRD_PARTY.md >>SHA256SUMS && shasum -a 256 -c SHA256SUMS)
python3 -B scripts/package-update.py dist/images >>dist/images/SHA256SUMS
unzip -tq dist/images/OmegaPI-update.zip
# Recheck the packaged image set, including its optional USB selector.
python3 "$workdir/scripts/check-artifacts.py" dist/images
(cd dist/sources && shasum -a 256 -- * > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
        echo '### Debian 12 · mipsel'
        kernel=$(cat dist/images/KERNEL_REVISION)
        echo "Linux source [ELGLabs/linux@$kernel](https://github.com/ELGLabs/linux/commit/$kernel)"
        echo
        echo 'The MIPS guest booted Debian with SysV init. Three virtual radios exercised WPA2, DHCP, mDNS, HTTPS login, the file editor, a web terminal, SSH password rotation, key login, AP reconfiguration, DNS and NAT. A writable root retained its password and SSH host key. A mismatched UUID left the disk unchanged.'
        echo
        echo 'Download the images and matching sources from the artifacts section of this run.'
        echo 'Use the SquashFS and uImage from this same build. This is a RAM-boot image for the 128 MiB board.'
        echo
        echo '~~~text'
        cat dist/images/SHA256SUMS
        echo '~~~'
    } >> "$GITHUB_STEP_SUMMARY"
fi
