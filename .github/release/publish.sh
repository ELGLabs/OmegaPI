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
    cmp scripts/console.commit sources/console.commit
    cmp scripts/wifi-manager.commit sources/wifi-manager.commit
    for name in Onion-Console wifi-manager; do gzip -t "sources/$name.tar.gz"; done
    xz -t images/OmegaPI-console.tar.xz
    cp images/OmegaPI-console.tar.xz assets/
    test -s sources/linux-omegapi.tar.gz
    test "$(cut -c1-16 images/rootfs.sha256)" = "$id"
    (cd images && zip -q0 "../assets/$prefix-boot-kit.zip" *)
    (cd sources && zip -q0 "../assets/$prefix-sources.zip" *)
    note='Use the bootloader and card from this release together. A bootloader from another release can start OpenWrt instead.'
fi
python3 scripts/uboot_bundle.py assets/OmegaPI-uboot.zip images cards
if [[ "$tag" != v0.1.0 ]]; then
    # Only the finished archives have the release-specific SHA-256 values.
    python3 .github/release/package-start.py assets "$tag"
    unzip -tq images/OmegaPI-update.zip
    cmp images/OmegaPI-console.tar.xz <(unzip -p images/OmegaPI-update.zip OmegaPI-update/OmegaPI-console.tar.xz)
    cmp images/REVISION <(unzip -p images/OmegaPI-update.zip OmegaPI-update/REVISION)
    cmp <(unzip -p images/OmegaPI-update.zip OmegaPI-update/scripts/console_update.py) scripts/console_update.py
    test "$(tar -xOJf images/OmegaPI-console.tar.xz OmegaPI-console/files/usr/local/lib/omegapi-web/VERSION)" = "${tag#v}"
    grep -Fxq "VERSION = \"${tag#v}\"" src/onion.py
    cp images/OmegaPI-update.zip assets/
fi
(
    cd assets
    for file in *; do
        if [[ "$file" != SHA256SUMS ]]; then sha256sum -- "$file" >> SHA256SUMS; fi
    done
)
docs_ref=$tag
if [[ "$tag" == v0.1.0 ]]; then
    docs_ref=6ce9df888d70a7e63307b6135aab84339b777051
    login='Use the UART0 console at 115200 8N1. Persistent prompts for a password. RAM opens a temporary root shell.'
else
    login='Join **Omega-XXXX** with **12345678**. Run **ssh root@192.168.3.1** and enter **onioneer**. At the current password prompt, enter **onioneer** again and choose a new root password. Reconnect and run **omega wifi passwd**. The defaults are public. Change both immediately. RAM resets them on every boot.'
fi
console_note=''
if [[ "$tag" != v0.1.0 ]]; then
    console_note="**Web console** — After changing the root password, run \`omega-web fingerprint\` in SSH and compare the certificate at https://192.168.3.1/. [Wi-Fi sharing, Terminal and Files](https://github.com/$GH_REPO/blob/$tag/docs/console.md)."
fi
guide="https://github.com/$GH_REPO/blob/$docs_ref/docs/install.md"
download="https://github.com/$GH_REPO/releases/download/$tag"
if [[ "$tag" == v0.7.0 ]]; then
    console_note="$console_note

### Already running Debian on a Persistent card?

Download [OmegaPI-update.zip]($download/OmegaPI-update.zip) and [SHA256SUMS]($download/SHA256SUMS). [Check and install the update](https://github.com/$GH_REPO/blob/$tag/docs/update.md) from macOS or Linux. It supports the stock v0.3.0, v0.4.1, v0.4.2, v0.5.0 and v0.6.0 applications. Keep your current card, kernel, U-Boot and Arduino sketch. Keep the update folder for rollback.

### New in v0.7.0

- English and Vietnamese setup, Wi-Fi recovery, optional BSSID selection and a clearer view of pending network changes.
- GPIO edge monitoring, more local Onion commands, GPS and camera controls, and a compact \`onion doctor\` report.
- Full images include 32 MiB of compressed swap in RAM when available and improved MQTT service management.

The [hardware notes](https://github.com/$GH_REPO/blob/$tag/docs/board-results.md) distinguish the application trial on the existing Arduino Dock 2 system from the emulated tests of the new boot set. The 64 MiB modules are unsupported."
elif [[ "$tag" == v0.6.0 ]]; then
    console_note="$console_note

### GPIO and Dock support

Choose **GPIO Tool → Connected Dock** or run \`omega dock info\`. The default is Arduino Dock 2. [View the header maps and commands](https://github.com/$GH_REPO/blob/$tag/docs/docks.md) for Expansion Dock, Power Dock, Arduino Dock and other carriers. The optional sketch is a separate download from the source tree. Installing Debian leaves the ATmega alone.

**Already on v0.3.0, v0.4.1, v0.4.2 or v0.5.0 Persistent?** Use the [console update]($download/OmegaPI-console.tar.xz) and [follow these steps](https://github.com/$GH_REPO/blob/$tag/docs/console.md#update-a-persistent-card). It keeps your installed kernel, U-Boot and settings. Use the full v0.6.0 image for all ten pin groups. GPIO18 now starts in GPIO mode."
elif [[ "$tag" == v0.5.0 ]]; then
    console_note="$console_note

### Already running OmegaPI?

Use [the console update]($download/OmegaPI-console.tar.xz) on stock v0.3.0, v0.4.1 or v0.4.2 Persistent cards. [Follow the in-place instructions](https://github.com/$GH_REPO/blob/$tag/docs/console.md#update-a-persistent-card). This keeps the card, kernel and bootloader together.

The bilingual desktop includes 20 local apps, mobile keyboard fixes, a tabbed editor, Wi-Fi sharing and hardware controls. The full image also includes the updated 1-Wire kernel driver, mDNS, cron, network time, MQTT and read-only USB data mounts. See the [Onion 0.3.4 compatibility guide](https://github.com/$GH_REPO/blob/$tag/docs/onion-0.3.4.md)."
fi
cat >release-notes.md <<EOF
Debian 12 Bookworm with Linux 7.4 for the **Omega2+ and Omega2S+** (128 MiB RAM, 32 MiB flash).

### [Install Debian on your Omega]($guide)

1. [Write the card]($guide#prepare-the-card). Use [Persistent]($download/$prefix-persistent.img.zip) to save your files or [RAM]($download/$prefix-ram.img.zip) for a temporary session. Writing the image **erases the card**.
2. [Try Debian over UART]($guide#try-debian-over-uart). Download the [boot kit]($download/$prefix-boot-kit.zip) and [U-Boot ZIP]($download/$prefix-uboot.zip). This test leaves the installed bootloader alone.
3. [Log in]($guide#first-boot). $login

$console_note

**Want Debian to start automatically?** Follow the [illustrated Web Recovery steps]($guide#install-u-boot-with-web-recovery) after testing the card. Flashing U-Boot is experimental. It requires wired Ethernet and can disable recovery if interrupted.

$note

Use **SHA256SUMS** to check downloads and **IMAGES.sha256** to check extracted cards. [Debian, kernel and project sources]($download/$prefix-sources.zip) are separate. The U-Boot ZIP includes its own source.
EOF
if [[ "$tag" != v0.1.0 ]]; then
    {
        echo
        echo "### Setup tools"
        echo
        echo "[Offline setup guide]($download/setup.html) · [Mac serial launcher]($download/OmegaPI-start.zip) · [Hướng dẫn tiếng Việt](https://github.com/$GH_REPO/blob/$tag/docs/install.vi.md)"
        echo
        echo "Boot set \`$id\`. The Mac launcher verifies the boot kit and U-Boot ZIPs for this release before opening UART."
    } >>release-notes.md
fi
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
