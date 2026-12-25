# OmegaPI

[![Build Debian 12 rootfs](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml/badge.svg)](https://github.com/ELGLabs/OmegaPI/actions/workflows/rootfs.yml)
[![License GPL-2.0-only](https://img.shields.io/badge/license-GPL--2.0--only-blue.svg)](LICENSE)

Boot Debian 12 Bookworm on an Onion Omega2S-series board with Linux 7.4 and a read-only root filesystem on microSD. The original Onion U-Boot supports a [one-time serial boot](docs/boot.md). A board with the [SD-first U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) installed can start Debian directly from the matching card on power-up.

The hardware test reached a Debian root shell on an MT7688 module with **128 MiB RAM and 32 MiB SPI NOR**. The stock firmware and Linux device tree identify this configuration as `Onion Omega2+`. The builds here assume 128 MiB. Do not use them on a 64 MiB module.

> [!WARNING]
> This is a lab image. With the default SquashFS root, the first local UART session opens a root shell without a password, including after an automatic boot. Keep physical access restricted. The root account starts locked for normal logins. Onboard Wi-Fi and Ethernet start unconfigured. No SSH server or open access point runs by default. Changes to the 40 MiB RAM overlay disappear on reboot.

For an installation that keeps packages and files across restarts, use the [optional writable ext4 root](docs/persistent-root.md) on a separate USB partition or SD partition 2. It prompts for a root password at first boot. You can [save a Wi-Fi profile](docs/peripherals.md#remember-a-connection-on-a-writable-installation) for automatic startup. The original OpenWrt partition remains a read-only carrier under Debian.

## Use the board

The hardware profile enables the MT7688 Wi-Fi radio with per-board calibration, DSA Ethernet, GPIO, the status LED and button, PWM0, optional PWM2/3, I²C, SPI CS1, all three UARTs, the Arduino Dock 2 ISP interface and USB host drivers. The [hardware guide](docs/peripherals.md) lists pin assignments, verification status and the supported subset of `gpioctl`, `fast-gpio`, `omega2-ctrl` and `arduino-dock`. Existing Python programs can use the [Onion GPIO, I²C and SPI adapters](docs/peripherals.md#python-3-compatibility). Start with these read-only checks on Debian.

```sh
omega status
omega-selftest
omega gpio list
omega wifi status
```

The [experimental U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) adds an SD-first boot path. You can [try its SD reader from RAM](docs/boot.md#optional-sd-kernel) on the stock monitor. This repository never installs a bootloader.

## Get a build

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

The second artifact, `omegapi-sources-<commit>`, contains the project's source, the Linux source tarball and matching Debian source archives. Both artifacts are retained for 14 days, subject to GitHub policy. Download both if you plan to redistribute a build.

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
