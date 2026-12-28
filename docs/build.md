# Build and test

## Build locally

On Linux or macOS, install Git, Docker, Bash, Node.js with npm, Python 3.11+, curl, gzip, shasum and `qemu-system-mipsel`. The emulator is part of `qemu-system-mips` on Ubuntu and `qemu` in Homebrew.

```sh
git clone https://github.com/ELGLabs/OmegaPI.git
cd OmegaPI
./scripts/rebuild.sh all
```

The script prints the new `build/rebuild.*/out/` directory and leaves any existing `out/` untouched. For a kernel-only build, place a verified SquashFS, `packages.tsv` and `rootfs.sha256` in `out/`, then run `./scripts/rebuild.sh kernel`. To build a complete card, follow [MicroSD images and releases](#microsd-images-and-releases).

## Console and CLI

A full rebuild fetches [Onion-Console](https://github.com/ELGLabs/Onion-Console/tree/OmegaPI)
and [wifi-manager](https://github.com/ELGLabs/wifi-manager/tree/OmegaPI) by the commits
in `scripts/console.commit` and `scripts/wifi-manager.commit`. The web build uses
`npm ci --ignore-scripts` and the lockfile. Only the offline output runs on the Omega.
Both source snapshots ship in `OmegaPI-sources.zip`. The console also serves its
own source. To build the two components locally, run the following from the repository root.

```sh
dest=$(mktemp -d)
bash scripts/build-console.sh "$dest"
ls "$dest/Onion-Console/omegapi/dist"
```

The full build also produces [OmegaPI-console.tar.xz](console.md#update-a-persistent-card)
from the same application files and Debian packages. Its installer recognizes the stock application files
on v0.3.0, v0.4.1, v0.4.2, v0.5.0 and v0.6.0 Persistent cards. It leaves the kernel and bootloader in place.
The [v0.7.0 updater](update.md) also checks a second install and offers rollback to the previous application files.

For layout and interaction checks, follow the [Chromium test instructions](https://github.com/ELGLabs/Onion-Console/tree/OmegaPI/omegapi#browser-checks). The Actions workflow runs these checks separately in Chrome on Ubuntu with a loopback HTTPS fixture and an echo terminal. It covers the VI and EN layouts, app switching, dropped requests and Android keyboard events. Separate Android 16 emulator checks with Chrome and WebView 133 exercised login, rotation, scrolling, a sample Wi-Fi scan, terminal input and a multiline file save. These browser tests use simulated devices. The MIPS tests below exercise Debian and the actual web service.

## Kernel source

The board and Malta tests use the [OmegaPI branch of ELGLabs/linux](https://github.com/ELGLabs/linux/tree/OmegaPI), forked from [Linux v7.4](https://github.com/torvalds/linux/tree/v7.4). The build fetches the exact commit in [scripts/linux.commit](../scripts/linux.commit). Updating the branch or upstream Linux has no effect on an existing pin.

The host caches Git objects under `build/linux.git` and exports the pinned tree with `git archive`. Extraction runs inside Linux to preserve filenames that differ only in case. The board uses `omegapi_defconfig`. QEMU uses `omegapi_malta_defconfig`. The build sets the generated initramfs path, selects uncompressed initramfs data before the final kernel compression and enables zram in both kernels. It never applies source patches.

To change the kernel, commit and push the change on the kernel fork, update `scripts/linux.commit` to the reviewed 40-character commit ID and run `./scripts/rebuild.sh all`. Check the board and simulator results before releasing. For an upstream version change, also review the versioned filenames, release metadata and compatibility checks. A pinned U-Boot checks the entire kernel image, so keep the existing card and boot kit until you have tested a new pairing.

New source artifacts include `linux-omegapi.tar.gz`, the tree used for both kernels. The boot kit, source bundle and card artifact record the same `KERNEL_REVISION`. The hardware-paired [v0.1.0 release](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) retains its original kernel and sources.

## U-Boot

The [combined build](../.github/workflows/rootfs.yml) runs in OmegaPI. Each run pins [the bootloader fork](https://github.com/ELGLabs/omega2-bootloader) to [scripts/uboot.commit](../scripts/uboot.commit) and builds against that run's SquashFS and uImage. No artifact from a different run is used. The matching `monitor-pair.h` must agree byte for byte with the header from the card builder.

After `./scripts/rebuild.sh all`, use the isolated directory printed by that command. In a fresh checkout with Docker, QEMU, zip, unzip and sha256sum, run the same remaining steps as CI.

```sh
work=build/rebuild.XXXXXXXX  # replace with the path printed above
./scripts/ci-cards.sh "$work"
./scripts/build-uboot.sh "$work"
(cd dist/uboot && sha256sum -c UBOOT.sha256)
python3 scripts/uboot_bundle.py dist/uboot/OmegaPI-uboot.zip "$work/out" dist/cards
```

The compiler runs offline in Debian Bookworm. The source archive includes the fork's configuration and board code. The container replaces the unused minifier with an empty filename for the wrapper to move aside before compilation. The legacy timestamp is fixed to the time of the hardware-tested monitor. The archived v0.1.0 kit must reproduce its exact unpadded code digest. A new build has its own pairing.

The MIPS model tests relocation, reset-menu selection, SD timeouts, rejected media, a kernel with a changed header and fallback. It then executes the paired monitor against both whole-card images and compares the decompressed kernel with a host decode at Linux entry. The stubbed DRAM and SPI peripherals cannot establish physical flash compatibility. QEMU separately boots Debian from disposable copies of the cards.

The U-Boot bundle contains the 192 KiB SPI file padded with erased bytes, its original code length, the RAM-only diagnostic, build recipes, source, notices, release revision, card checksums and [installation guide](install.md). It contains no SPI dump, environment or factory data.

## Development builds

Choose a successful `main` run in [GitHub Actions](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml). Artifacts are retained for 14 days. [Tagged releases](https://github.com/ELGLabs/OmegaPI/releases) also include matching sources and checksums.

- `OmegaPI-cards` contains the persistent and RAM image ZIPs.
- `OmegaPI-uboot` contains `OmegaPI-uboot.zip` and its SHA-256 checksum.
- `OmegaPI-sources` contains the project source, Linux and the corresponding Debian source packages.
- `OmegaPI-boot-kit` contains the boot kit below. Check out the commit recorded in `REVISION`, extract the kit into `out/` and run `./scripts/verify-local.sh`. Keep the kernel, root and serial receiver together.

| File | Use |
| --- | --- |
| `debian12-mipsel.sqfs` | Compressed root filesystem used by the board |
| `debian12-mipsel.tar.xz` | Same filesystem for extraction, inspection or customization |
| `OmegaPI-console.tar.xz` | In-place console and command update with its installer and packages |
| `OmegaPI-update.zip` | [Mac and Linux updater](update.md) with the same console archive, verification data and a bilingual guide |
| `debian-usb.ext4.xz`, `debian12-<id>.sqfs.root` | Optional USB partition image and matching SD selector |
| `omega2s-7.4-ram.uImage` | Legacy U-Boot RAM image with built-in device tree and initramfs |
| `omega2s-128.dtb`, `linux-7.4-omega.config` | Board device tree and kernel configuration |
| `uart-to-ram.bin`, `sd-upload-rx` | Helpers for the U-Boot RAM transfer and optional stock Linux SD upload |
| `packages.tsv`, `source-packages.tsv` | Installed packages and their exact source versions |
| `SHA256SUMS`, `rootfs.sha256`, `REVISION`, `KERNEL_REVISION` | Integrity checks, project revision and kernel revision |

## Build graph

1. The [workflow](../.github/workflows/rootfs.yml) runs on Ubuntu 24.04 with read-only repository permissions. It installs QEMU, compiles [the optional Arduino Dock sketch](../examples/OmegaDockGPIO/OmegaDockGPIO.ino) for ATmega328P with [avr-g++](../scripts/check-arduino.sh) and builds two Debian Bookworm Docker layers. The actions are pinned by commit.
2. [prepare.sh](../scripts/prepare.sh) verifies the Debian archive signature and runs the foreign first stage of debootstrap for little-endian MIPS. It downloads the Debian Malta kernel and matching modules for the emulator.
3. An offline MIPS guest configures packages from the signed Debian archive in a disposable virtual disk. The guest exports the root archive to a second disk. The host reads it with `debugfs`.
4. [pack-root.sh](../scripts/pack-root.sh) configures SysV init, removes bootstrap SSH host keys and leaves root locked. On a new installation [omega-first-boot](../src/omega-first-boot) provisions the public initial password and requires a change. [omega-ssh](../src/omega-ssh) creates the host key on the device and restricts the listener to the AP.
5. [fetch-kernel.sh](../scripts/fetch-kernel.sh) fetches the pinned Linux commit. [unpack-kernel.sh](../scripts/unpack-kernel.sh) checks the archive checksum and commit ID before extraction. The build enables FPU emulation for the MIPS 24KEc, SD, ext4, loop, SquashFS and OverlayFS. It embeds the device tree, initramfs, signed regulatory database and pinned MT7628 firmware. The unmodified [radio files](../scripts/firmware/) and their license ship in the source tree. Their SHA-256 hashes are checked offline by [fetch-firmware.sh](../scripts/fetch-firmware.sh). The receiver and kernel are paired with the generated root image.
6. The offline smoke test boots the same SquashFS using an emulated 24KEc with 128 MiB RAM and a Debian Malta kernel. It checks that Debian reaches a console with SysV init as PID 1, then runs `omega-selftest` to validate the Python bindings, board utilities, firmware files and AVRDUDE programmer definition. The board uses the MT7688 uImage, which is separately checked for type, checksums, load address, device tree and initramfs.
7. [qemu-radio.sh](../scripts/qemu-radio.sh) includes three virtual radios and a virtual Ethernet pair. [The guest test](../tests/radio-sim.sh) checks the SSID, WPA2, DHCP, mDNS, SSH binding, password and key login, the HTTPS console, file editing, the terminal and a changed AP address. An isolated router and clients exercise the Debian NTP client, DNS, NAT, wired client and host modes and sharing in both directions. The simulated time server runs only in the router namespace. No physical interface is attached.
8. A second, isolated Linux 7.4 Malta build runs the [GPIO test](../tests/gpio-sim.sh). Only the simulator uses the [Linux gpio-sim driver](https://docs.kernel.org/admin-guide/gpio/gpio-sim.html) with a label and offset matching bank 0. It exercises line direction, value changes, release and protected-pin rejection. A [test-only peripheral](https://github.com/ELGLabs/linux/blob/OmegaPI/drivers/gpio/omegapi-avr.h) responds to the actual AVRDUDE GPIO bit stream using the [ATmega328P serial programming instructions](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7810-Automotive-Microcontrollers-ATmega328P_Datasheet.pdf#page=256). It checks a missing Dock, a wrong chip signature, the expected signature, backup to Intel HEX, verification against known data, refusal to overwrite an existing backup and release of all four lines. No write commands are implemented in the model. It cannot validate electrical timing or level shifting. The same guest registers [virtual I²C and SPI targets](https://github.com/ELGLabs/linux/blob/OmegaPI/drivers/spi/omegapi-buses.c) for the [Python adapter test](../tests/omega-buses.py). It checks I²C register and raw writes, a repeated-start read, SPI CS1 write-then-read and GPIO input/output. The board kernel has no simulator.
9. [qemu-disk.py](../tests/qemu-disk.py) checks a mismatched UUID and boots a disposable copy of the USB root twice. It verifies password, file, SSH host key and AP profile persistence, including removal of a profile. A virtual USB stick must mount under `/mnt` with an unchanged digest, then accept an explicit write on the second boot. A virtual Ethernet pair checks temporary and saved host modes. The guest also disables time synchronization, restarts and enables it again. Only the pristine image with a locked account is packaged.
10. Pushes to `main` that affect the build and manual dispatches publish artifacts. Pull requests build and test without publishing. Source bundles are uploaded before binary artifacts. The workflow requires no repository secrets, has no release permission and never connects to physical hardware.

### Dock regression checks

The kernel build runs [check-pinmux.py](../tests/check-pinmux.py) on the compiled DTB. It compares pin numbers, mode names, register fields and default states with the CLI and verifies that the hardware groups do not overlap. To rerun it on a v0.6.0 or newer boot kit, install `device-tree-compiler` and run `python3 tests/check-pinmux.py out/omega2s-128.dtb`.

To exercise the optional Arduino sketch without a physical Dock, use Node.js 20.19 or later and install `arduino-core-avr`, `gcc-avr`, `binutils-avr` and `avr-libc` on Debian or Ubuntu. The simulation sends UART frames to the compiled program, checks the GPIO and ADC results and samples six PWM outputs. No firmware is uploaded.

```sh
npm ci --prefix tests/avr --ignore-scripts --no-audit --no-fund
bash scripts/check-arduino.sh --simulate
```

## Files worth changing

| Goal | File |
| --- | --- |
| Select target packages | [scripts/prepare.sh](../scripts/prepare.sh) |
| Adjust the Debian root or timezone | [scripts/pack-root.sh](../scripts/pack-root.sh) |
| Change the serial development console | [src/console](../src/console) |
| Configure SD and serial pins | [arch/mips/boot/dts/ralink/omegapi.dts](https://github.com/ELGLabs/linux/blob/OmegaPI/arch/mips/boot/dts/ralink/omegapi.dts) |
| Inspect the SD driver | [drivers/mmc/host/mtk-sd.c](https://github.com/ELGLabs/linux/blob/OmegaPI/drivers/mmc/host/mtk-sd.c) |
| Update the board tools | [src/omega.py](../src/omega.py) |
| Inspect the read-only factory provider | [drivers/nvmem/omega-factory.c](https://github.com/ELGLabs/linux/blob/OmegaPI/drivers/nvmem/omega-factory.c) |
| Change expansion pin multiplexing | [drivers/pinctrl/omega-pins.c](https://github.com/ELGLabs/linux/blob/OmegaPI/drivers/pinctrl/omega-pins.c) |
| Select built-in kernel features | [arch/mips/configs/omegapi_defconfig](https://github.com/ELGLabs/linux/blob/OmegaPI/arch/mips/configs/omegapi_defconfig) |
| Inspect the Malta test configuration | [omegapi_malta_defconfig](https://github.com/ELGLabs/linux/blob/OmegaPI/arch/mips/configs/omegapi_malta_defconfig) |
| Build a separate writable root | [scripts/make-disk-root.sh](../scripts/make-disk-root.sh) and [src/persistent.h](../src/persistent.h) |
| Inspect the SD, loop and overlay handoff | [src/init.c](../src/init.c) |

Logs stay in the generated directory under `build/`. A kernel-only rebuild skips the QEMU package bootstrap.

The rootfs build tracks the signed Bookworm main archive. Exact package versions are recorded in each run. Timestamps, build IDs and package updates can change hashes between runs. Keep the kernel and root image paired. Do not overwrite a tested root image with an unrelated CI artifact.

The serial tests in `./scripts/verify-local.sh` run against simulated transcripts and do not send data to a device. The optional upstream compatibility check and UART fallback simulation require the additional source and emulator build trees described by their respective scripts.

## MicroSD images and releases

A normal build creates a pair of whole-card ZIPs under the `OmegaPI-cards` Actions artifact. Each archive contains one raw MBR disk image. Partition 1 starts at 4 MiB and holds 128 MiB of ext4 data. It contains the same kernel under `omega.uimg` and `omega-<id>.uimg`, plus the matching SquashFS. The persistent image also includes a UUID selector and a second ext4 partition of 1536 MiB. It leaves the rest of the card unallocated. Never overwrite an existing OpenWrt extroot card with these images.

To assemble the same layouts locally, put one verified boot kit in `out/` in a clean checkout. Run the following commands with Docker running. These scripts create regular files under `build/` and do not access a physical card.

```sh
docker build -t omegapi-bookworm:local - <Dockerfile
docker build -t omegapi-linux:local - <Dockerfile.kernel
docker run --rm --network none -v "$PWD:/work" \
  -e DISK_OWNER="$(id -u):$(id -g)" omegapi-linux:local bash scripts/make-cards.sh
ls -lh build/cards/
```

The builder checks the uImage and root pairing, the selector UUID and the Debian marker. It runs `e2fsck`, reads the boot files back with `debugfs` and compares both partitions with their source files. The Actions tests then boot temporary copies on MIPS Malta with the same initramfs logic and the guest disk names substituted for the SD device names. Persistent mode must prompt for a password and retain a file across two boots. Test credentials only exist on temporary copies.

### Release filenames

Only the release tag changes in the download URL. Each release uses the same filenames.

| Download | Contents |
| --- | --- |
| `OmegaPI-persistent.img.zip` | `OmegaPI-persistent.img` with a writable Debian partition |
| `OmegaPI-ram.img.zip` | `OmegaPI-ram.img` with a temporary overlay |
| `OmegaPI-boot-kit.zip` | Kernel, root filesystem and transfer tools |
| `OmegaPI-uboot.zip` | Paired U-Boot, diagnostic and corresponding source, starting in v0.2.0 |
| `OmegaPI-sources.zip` | Corresponding sources and build instructions |
| `OmegaPI-start.zip` | Mac UART launcher with the exact release digests and an offline setup guide |
| `setup.html` | Offline guide for the two published card archives |
| `OmegaPI-update.zip` | Standalone Mac and Linux application updater, starting in v0.7.0 |
| `OmegaPI-console.tar.xz` | Application package for a manual update |

Keep each release in its own directory. Check `SHA256SUMS` for the downloads and `IMAGES.sha256` for the extracted images. The version identifiers inside the ext4 filesystem and `monitor-pair.h` still select the matching boot files.

### For maintainers

Push a signed annotated version tag such as `v0.7.0` on a reviewed commit to start [Release U-Boot and Debian 12](../.github/workflows/release.yml). For new versions the workflow calls the complete Debian build, downloads that run's artifacts and checks their revisions and hashes. It stages a draft, compares the GitHub asset digests with the SHA-256 manifest and publishes only when they match. A manual run of the release workflow on `main` with both inputs blank rebuilds the cards and bootloader for the original hardware pair without publishing. Use the build workflow for a fresh set. Ordinary branch pushes do not create releases.

If a release runner times out after the same commit has already passed the full build, open **Actions → Release U-Boot and Debian 12 → Run workflow** on `main`. To publish, fill in **both** the existing signed tag and the numeric ID from the successful main push build URL. This path requires a GitHub-verified annotated tag and commit, the original repository, the same commit SHA and all four unexpired artifacts from that one run. The workflow checks the artifact digests and executes the tagged revision's release checks. It refuses to replace a published release. The original v0.1.0 pair is excluded.

#### If GitHub keeps the verified release in draft

GitHub can [require workflow write permission](https://docs.github.com/en/rest/releases/releases#update-a-release) when the target commit and the default branch differ under `.github/workflows/`. The built-in Actions token cannot receive this permission. A maintainer who already has the required access can finish the existing draft from their own checkout.

1. Confirm the workflow reached **GitHub verified all release assets**. Use the run's exact tag and source commit. If a check failed or a download is missing, stop and resolve that issue.
2. From the repository root, verify the tag locally and compare the downloaded manifest to GitHub's digests. Review the draft and its release notes before publishing. Use a new temporary folder so files from another build cannot be mixed in.

```sh
set -eu
tag=v0.7.0  # Replace with the pending tag
dir=$(mktemp -d)
git verify-tag "$tag"
sha=$(git rev-parse "$tag^{commit}")
test "$(gh api "repos/ELGLabs/OmegaPI/commits/$tag" --jq .sha)" = "$sha"
gh release view "$tag" --json isDraft,assets >"$dir/draft.json"
gh release download "$tag" -D "$dir" -p SHA256SUMS -p SD-REVISION -p KERNEL_REVISION
python3 .github/release/verify-assets.py "$dir/draft.json" "$dir/SHA256SUMS"
(cd "$dir" && grep -E '  (SD-REVISION|KERNEL_REVISION)$' SHA256SUMS | shasum -a 256 -c -)
test "$(cat "$dir/SD-REVISION")" = "$sha"
test "$(git show "$tag:scripts/linux.commit")" = "$(cat "$dir/KERNEL_REVISION")"
gh release view "$tag"
```

3. After reviewing these results, publish the verified draft with `gh release edit "$tag" --verify-tag --target "$sha" --draft=false --latest`. Check the public page and download the files again. The signed tag stays unchanged.

The first release, `v0.1.0`, preserves boot set `bbdfc2e558a56b07` for boards already pinned to that kernel. Rebuilding from a moving mirror would change the pair. Actions takes the archived boot kit and matching sources from revision [1005158](https://github.com/ELGLabs/OmegaPI/tree/1005158), verifies the [two input hashes](../.github/release/v0.1.0.sha256), builds both whole-card images, boots them in QEMU and runs the [U-Boot filesystem reader](https://github.com/ELGLabs/omega2-bootloader/tree/0ee7d63) against each. The compatible monitor checks the root ID, kernel length and CRC32 recorded in `monitor-pair.h`. New releases can require a new pairing even if the Debian version stays the same.
