#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Publish a verified artifact set from this tag, never a local working tree.
set -euo pipefail
tag=$GITHUB_REF_NAME
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$GITHUB_REF" == "refs/tags/$tag" ]]
export GH_REPO=$GITHUB_REPOSITORY
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(gh api "repos/$GH_REPO/commits/$tag" --jq .sha)" = "$GITHUB_SHA"
test "$(cat cards/SD-REVISION)" = "$GITHUB_SHA"
(cd cards && sha256sum -c CARDS.sha256)
(cd uboot && sha256sum -c UBOOT.sha256)
cmp <(unzip -p uboot/OmegaPI-uboot.zip UBOOT_REVISION) scripts/uboot.commit
for file in monitor-pair.h SD-REVISION IMAGES.sha256; do
    cmp <(unzip -p uboot/OmegaPI-uboot.zip "$file") "cards/$file"
done
id=$(awk -F'"' '$2 && $1 == "#define OMEGA_DEFAULT_ID " {print $2}' cards/monitor-pair.h)
[[ "$id" =~ ^[a-f0-9]{16}$ ]]
prefix=OmegaPI
mkdir assets
cp uboot/OmegaPI-uboot.zip assets/
cp cards/"$prefix"-{persistent,ram}.img.zip cards/{LICENSE,LICENSE.ralink,THIRD_PARTY.md,SD-REVISION,IMAGES.sha256,monitor-pair.h} assets/
for mode in persistent ram; do
    image="$prefix-$mode.img"
    expected=$(awk -v name="$image" '$2==name {print $1}' assets/IMAGES.sha256)
    [[ "$expected" =~ ^[a-f0-9]{64}$ ]]
    test "$(unzip -Z1 "assets/$image.zip")" = "$image"
    test "$(unzip -p "assets/$image.zip" | sha256sum | cut -d' ' -f1)" = "$expected"
done
if [[ "$tag" == v0.1.0 ]]; then
    # The original boot kit and corresponding sources were staged together.
    test "$id" = bbdfc2e558a56b07
    cp .github/release/v0.1.0.sha256 assets/SHA256SUMS
    # This historical kit is immutable and verified by the pinned hash.
    mkdir -p original
    gh release download v0.1.0 -R "$GH_REPO" -p 'OmegaPI-boot-kit.zip' -D original
    (cd original && grep '  OmegaPI-boot-kit.zip$' ../.github/release/v0.1.0.sha256 | sha256sum -c -)
    unzip -q original/OmegaPI-boot-kit.zip -d images
    note='This release uses the kernel and SquashFS that cold-booted on a physical 128 MiB board. Actions built the whole-card images and tested them in QEMU.'
else
    for part in images sources; do
        test "$(cat "$part/REVISION")" = "$GITHUB_SHA"
        (cd "$part" && sha256sum -c SHA256SUMS)
    done
    cmp images/source-packages.tsv sources/source-packages.tsv
    cmp images/KERNEL_REVISION sources/KERNEL_REVISION
    cmp scripts/linux.commit sources/KERNEL_REVISION
    cmp cards/KERNEL_REVISION sources/KERNEL_REVISION
    cp cards/KERNEL_REVISION assets/
    test -s sources/linux-omegapi.tar.gz
    test "$(cut -c1-16 images/rootfs.sha256)" = "$id"
    (cd images && zip -q0 "../assets/$prefix-boot-kit.zip" *)
    (cd sources && zip -q0 "../assets/$prefix-sources.zip" *)
    note='Actions built the kernel, Debian root and microSD images together. This build has its own bootloader pairing. Check monitor-pair.h before replacing an existing card.'
fi
python3 scripts/uboot_bundle.py assets/OmegaPI-uboot.zip images cards
(
    cd assets
    for file in *; do
        if [[ "$file" != SHA256SUMS ]]; then sha256sum -- "$file" >> SHA256SUMS; fi
    done
)
docs_ref=$tag
if [[ "$tag" == v0.1.0 ]]; then docs_ref=main; fi
cat >release-notes.md <<EOF
Debian 12 Bookworm mipsel with Linux 7.4 for the 128 MiB MT7688 Omega2S+ / Omega2+.

### Quick start

Read the [installation guide](https://github.com/$GH_REPO/blob/$docs_ref/docs/install.md) first. The [OmegaPI-uboot.zip](https://github.com/$GH_REPO/releases/download/$tag/OmegaPI-uboot.zip) bundle contains the matching experimental 192 KiB bootloader, RAM diagnostic and source. A failed SPI update can disable recovery. With UART alone, use the RAM diagnostic.

1. Download **[$prefix-persistent.img.zip](https://github.com/$GH_REPO/releases/download/$tag/$prefix-persistent.img.zip)** for a writable 1.5 GiB Debian partition. Choose **[$prefix-ram.img.zip](https://github.com/$GH_REPO/releases/download/$tag/$prefix-ram.img.zip)** for a temporary 40 MiB overlay. Extract the ZIP.
2. Write the extracted .img to a spare microSDHC or microSDXC card of at least 4 GB with [balenaEtcher](https://etcher.balena.io/). **This erases the card.** Keep any OpenWrt extroot card separate.
3. Use the matching SD-first U-Boot and power on with SW_RST released. For stock U-Boot, use the boot kit and the [one-time boot instructions](https://github.com/$GH_REPO/blob/$docs_ref/docs/install.md#try-debian-over-uart).
4. Open UART0 at 115200 8N1. Persistent mode asks you to set a root password at first boot. RAM mode gives the first local console a root shell without a password.

$note

The SD images contain no bootloader. A pinned bootloader requires the same ID, kernel length and CRC. Use **SHA256SUMS** for downloads and **IMAGES.sha256** for extracted cards. The sources ZIP contains matching Debian sources, Linux and the build recipes. See [the README](https://github.com/$GH_REPO/blob/$docs_ref/README.md) for details.
EOF
if gh release view "$tag" --json isDraft >draft.json 2>/dev/null; then
    test "$(jq -r .isDraft draft.json)" = true
else
    gh release create "$tag" --verify-tag --draft --title "OmegaPI $tag" --notes-file release-notes.md
fi
# Never replace an existing published release. A failed upload stays a draft.
gh release upload "$tag" assets/* --clobber
gh release view "$tag" --json isDraft,assets >uploaded.json
python3 .github/release/verify-assets.py uploaded.json assets/SHA256SUMS
gh release edit "$tag" --verify-tag --target "$GITHUB_SHA" --draft=false --latest \
    --title "OmegaPI $tag" --notes-file release-notes.md
gh release view "$tag" --json url --jq .url
