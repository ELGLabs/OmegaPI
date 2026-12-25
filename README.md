# OmegaPI

[![Build Debian 12 rootfs](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml/badge.svg)](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml)
[![License GPL-2.0-only](https://img.shields.io/badge/license-GPL--2.0--only-blue.svg)](LICENSE)

Run Debian 12 Bookworm mipsel and Linux 7.4 on an Onion Omega2S+ or Omega2+ with **128 MiB RAM and 32 MiB SPI NOR**. The 64 MiB models are unsupported.

## Quick start

**Check your bootloader first.** The [SD-first U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) starts Debian directly. Stock Onion U-Boot needs the [one-time serial procedure](docs/boot.md) and matching boot kit. Writing the card leaves the installed bootloader unchanged.

| [v0.1.0 downloads](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) | First boot | Changes after reboot |
| --- | --- | --- |
| **[Persistent SD image](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/OmegaPI-bbdfc2e558a56b07-persistent.img.zip)** | Set a root password over UART, then log in as `root` | Saved to a 1.5 GiB ext4 partition |
| [RAM trial image](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/OmegaPI-bbdfc2e558a56b07-ram.img.zip) | First UART session opens a root shell without a password | Discarded with the 40 MiB RAM overlay |

1. Download one ZIP and extract its `.img`. Use [SHA256SUMS](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/SHA256SUMS) for downloads or [IMAGES.sha256](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/IMAGES.sha256) for extracted images.
2. Write the image to a **spare microSDHC or microSDXC card of at least 4 GB** using [balenaEtcher](https://etcher.balena.io/). Check the target before flashing. **This erases the card.** Keep the OpenWrt extroot card separate. Decline any prompt to initialize the ext4 card on macOS.
3. With the board powered off, insert the card. Open UART0 at **115200 8N1**. With compatible SD-first U-Boot, apply power with SW_RST released. The [tested board](docs/board-results.md#automatic-boot-from-power-on) reached the RAM shell in about 49 seconds.
4. Run `cat /run/omega-origin` and `df -h /`. Persistent mode reports `Debian ext4 persistent root`. If you see `tmpfs upper`, save your work elsewhere before restarting.

The [v0.1.0 boot kit](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/OmegaPI-bbdfc2e558a56b07-boot-kit.zip) matches boot set `bbdfc2e558a56b07` and kernel CRC32 `a5be437c`. A pinned bootloader also checks the kernel length (4,073,785 bytes). Check `monitor-pair.h` on [other releases](https://github.com/ELGLabs/OmegaPI/releases) before changing cards. A fresh build can have a different ID or CRC.

> [!WARNING]
> This is a lab image. With the default SquashFS root, the first local UART session opens a root shell without a password, including after an automatic boot. Keep physical access restricted. The root account starts locked for normal logins. Onboard Wi-Fi and Ethernet start unconfigured. No SSH server or open access point runs by default. Changes to the 40 MiB RAM overlay disappear on reboot.

The persistent image leaves extra card capacity unallocated. For a custom partition size or a USB root, see [writable ext4 root](docs/persistent-root.md). You can [save a Wi-Fi profile](docs/peripherals.md#remember-a-connection-on-a-writable-installation) for automatic startup.

## Use the board

The hardware profile enables the MT7688 Wi-Fi radio with per-board calibration, DSA Ethernet, GPIO, the status LED and button, PWM0, optional PWM2/3, I²C, SPI CS1, all three UARTs, the Arduino Dock 2 ISP interface and USB host drivers. The [hardware guide](docs/peripherals.md) lists pin assignments, verification status and the supported subset of `gpioctl`, `fast-gpio`, `omega2-ctrl` and `arduino-dock`. Existing Python programs can use the [Onion GPIO, I²C and SPI adapters](docs/peripherals.md#python-3-compatibility). Start with these read-only checks on Debian.

```sh
omega status
omega-selftest
omega gpio list
omega wifi status
```

The [experimental U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) adds an SD-first boot path. You can [try its SD reader from RAM](docs/boot.md#optional-sd-kernel) on the stock monitor. This repository never installs a bootloader.

## Get a development build

1. Open [Build Debian 12 rootfs](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml). Choose a successful `main` run, or use **Run workflow** if you have write access.
2. Download `omegapi-bookworm-mipsel-<commit>`. Open the matching source revision in a fresh directory, then extract the artifact contents into `out/` at the repository root.
3. Run `./scripts/verify-local.sh` with Python 3 and Bash. Keep the root image, kernel and serial receiver from the same run. The kernel checks the exact length and CRC of its root image.

| File | Use |
| --- | --- |
| `debian12-mipsel.sqfs` | Compressed root filesystem used by the board |
| `debian12-mipsel.tar.xz` | Same filesystem for extraction, inspection or customization |
| `debian-usb.ext4.xz`, `debian12-<id>.sqfs.root` | Optional USB partition image and matching SD selector |
| `omega2s-7.4-ram.uImage` | Legacy U-Boot RAM image with built-in device tree and initramfs |
| `omega2s-128.dtb`, `linux-7.4-omega.config` | Board device tree and kernel configuration |
| `uart-to-ram.bin`, `sd-upload-rx` | Helpers for the U-Boot RAM transfer and optional stock Linux SD upload |
| `packages.tsv`, `source-packages.tsv` | Installed packages and their exact source versions |
| `SHA256SUMS`, `rootfs.sha256`, `REVISION` | Integrity checks and source commit |

The `omegapi-cards-<commit>` artifact contains both ready-to-write image ZIPs. The `omegapi-sources-<commit>` artifact contains the project's source, Linux and matching Debian source archives. Actions artifacts have a 14-day retention period. Tagged [releases](https://github.com/ELGLabs/OmegaPI/releases) include the cards, boot kit, corresponding sources and checksums. See [how releases are built](docs/build.md#microsd-images-and-releases).

## Build locally

Use Linux or macOS with Docker, Bash, Python 3.9 or newer, curl, shasum and `qemu-system-mipsel`. On Ubuntu the emulator is in `qemu-system-mips`. On macOS the Homebrew `qemu` package provides it.

```sh
git clone https://github.com/ELGLabs/OmegaPI.git
cd OmegaPI
./scripts/rebuild.sh all
```

The script prints its isolated output directory under `build/rebuild.*/out/`. It leaves any existing `out/` untouched. To use a new build, put its files in a fresh checkout's `out/`. With a verified SquashFS, `packages.tsv` and `rootfs.sha256` in `out/`, run `./scripts/rebuild.sh kernel` to rebuild just the board kernel and transfer helpers.

GitHub Actions uses the same build and boots the resulting SquashFS in a 128 MiB MIPS Malta guest. The smoke test checks the Debian version, CPU architecture, read-only carrier, overlay mount, PID 1 and console prompt. Malta exercises the userspace and initramfs logic. The MT7688-specific kernel and SD wiring require physical hardware. See [build details](docs/build.md).

## Boot the board

**Already using the pinned SD-first bootloader?** Insert its matching microSD card, leave SW_RST released and apply power. No host, button press or serial command is needed. See the [tested boot sequence and file names](docs/board-results.md#automatic-boot-from-power-on). A different Actions build may require a different bootloader pairing.

**Using stock Onion firmware?** Read the [serial boot guide](docs/boot.md) before connecting power. Use a 3.3 V USB–UART adapter on UART0 and a separate board power supply. Place the SquashFS at `/omegapi-bookworm/debian12-<id>.sqfs` on the first ext4 partition. Use the first 16 characters of its SHA-256 as `<id>`. **Do not format a card used by OpenWrt extroot, and do not flash the uImage using a firmware updater.**

The tested board ran U-Boot 1.1.3 (Onion 4.3.0.3). It accepted `bootm` and had no usable `loadb` command. The macOS helper loads a small receiver into RAM, transfers the image, verifies its CRC with U-Boot and starts Linux. The kernel includes [board-specific SD changes](THIRD_PARTY.md) on top of upstream 7.4. The SD partition is mounted with `ro,noload`. The initramfs mounts SquashFS through a read-only loop device, adds a tmpfs upper layer and switches root before executing Debian's init as PID 1.

### Hardware result

With the paired U-Boot installed in SPI NOR, the test board reached the Debian shell **49 seconds after the first UART output** during a cold boot. The host only recorded the console. In an earlier [stock U-Boot trial](docs/boot.md#optional-sd-kernel), the Mac sent a 6,292-byte reader over UART and the shell appeared 82 seconds after the menu. Both tests used the kernel and root on SD. The [physical board results](docs/board-results.md) include GPIO, Arduino Dock 2, Wi-Fi, PWM and the earlier return to OpenWrt.

The initial hardware test used Debian 12.15 and took about 20 seconds from kernel start to the runlevel check, after the serial upload. New builds use the current Bookworm package set.

```text
Debian release 12.15
Architecture mipsel
Linux omegapi 7.4.0-omegapi
PID 1 executable /usr/sbin/init
Carrier /dev/mmcblk0p1 ext4 ro,noload
Debian squashfs /dev/loop0 lower, tmpfs upper
root@omegapi:~#
```

## License

OmegaPI is licensed under [GPL-2.0-only](LICENSE). Linux, the imported patches and individual Debian packages retain their respective licenses. See [third-party notices and source distribution](THIRD_PARTY.md).
