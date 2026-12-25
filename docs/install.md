# Install OmegaPI from U-Boot to Debian

This guide covers **Onion Omega2+ and Omega2S+ with 128 MiB RAM, 32 MiB SPI NOR and a 192 KiB boot partition**. Stop if the hardware or flash layout differs. The 64 MiB Omega2 and Omega2S are unsupported.

| Starting point | Route |
| --- | --- |
| A matching SD-first U-Boot is already installed | [Prepare the card](#prepare-the-card) and [boot Debian](#first-boot). Leave SPI alone. |
| Stock Onion firmware, UART only | [Try Debian over UART](#try-debian-over-uart). Repeat after power loss. |
| Stock Onion firmware, UART and Ethernet, verified SPI backup and a working external recovery method | Test the card over UART first. For unattended boot, [install the matched U-Boot](#install-the-matched-u-boot). |

**Already running the original OmegaPI v0.1.0 boot set?** Keep the [v0.1.0 card](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) with that bootloader. A newer card may fall back to OpenWrt. A new U-Boot is optional.

## Choose one release

From [OmegaPI Releases](https://github.com/ELGLabs/OmegaPI/releases), download these files **from one tag** into a fresh directory. Use the same tag for the checkout. The combined downloads start with v0.2.0.

| File | Purpose |
| --- | --- |
| `OmegaPI-persistent.img.zip` or `OmegaPI-ram.img.zip` | One complete microSD image. Persistent keeps packages and files. RAM discards changes at reboot. |
| `OmegaPI-uboot.zip` | Experimental SPI bootloader, RAM-only reader, source, licenses and matching metadata |
| `OmegaPI-boot-kit.zip` | Kernel, root filesystem, transfer tools and manifests for serial boot |
| `SHA256SUMS` and `IMAGES.sha256` | SHA-256 checks for downloads and extracted disk images |

Example for macOS or Linux with a persistent card. Run this in the download directory. If you choose the RAM image, change `mode=persistent` to `mode=ram`. Stop on any error or checksum mismatch.

```sh
set -eu
mode=persistent
for file in OmegaPI-uboot.zip OmegaPI-boot-kit.zip "OmegaPI-$mode.img.zip" IMAGES.sha256; do
    awk -v f="$file" '$2 == f {print}' SHA256SUMS | shasum -a 256 -c -
done
unzip "OmegaPI-$mode.img.zip"
awk -v f="OmegaPI-$mode.img" '$2 == f {print}' IMAGES.sha256 | shasum -a 256 -c -
unzip OmegaPI-uboot.zip -d uboot
(cd uboot && shasum -a 256 -c SHA256SUMS)
cmp IMAGES.sha256 uboot/IMAGES.sha256
git clone --depth 1 --branch v0.2.0 https://github.com/ELGLabs/OmegaPI.git
unzip OmegaPI-boot-kit.zip -d OmegaPI/out
cd OmegaPI
./scripts/verify-local.sh
python3 scripts/uboot_bundle.py ../OmegaPI-uboot.zip out ../uboot
```

The last check verifies the bootloader source revision, boot set ID, kernel length and CRC against your kit. The bootloader checks those three pairing values at boot. Keep the internal versioned files on the card unchanged. Checksums help detect corruption. Only use files from a trusted source.

## Prepare the card

1. Back up the card. Keep the original OpenWrt extroot card separate. Use a spare microSDHC or microSDXC card of at least 4 GB.
2. In [balenaEtcher](https://etcher.balena.io/) select the extracted `.img`, check the target card and flash it. **This erases the entire card.** Wait for verification before ejecting. Decline any macOS prompt to initialize the ext4 volume.
3. Power the board off before inserting the card. Connect a 3.3 V USB–UART adapter to UART0 with TX and RX crossed and a common ground. Leave adapter VCC disconnected. Power the board separately. Use **115200 8N1** with flow control off.
4. If you already have the matching SD-first loader, skip to [first boot](#first-boot). Otherwise test the card through the stock menu first.

The SD image contains no SPI bootloader. Partition 1 is the read-only boot volume. Persistent images also have a 1.5 GiB ext4 root on partition 2. Extra capacity is unallocated. See [storage options](https://github.com/ELGLabs/OmegaPI/blob/main/docs/persistent-root.md) for custom sizing.

## Try Debian over UART

This macOS path uses the original bootloader and the bundled `sd-read.bin` in RAM. It leaves the SPI bootloader unchanged. You can stop here if you have only UART.

1. In the checkout from above, run `mkdir -p build && cp ../uboot/sd-read.bin build/`. Do not put `OmegaPI-uboot.bin` there.
2. With the board off and the programmed SD inserted, connect the USB–UART adapter and run `ls /dev/cu.*`. Substitute the actual device in `screen /dev/cu.usbserial-XXXX 115200`. Use a single Screen session with the adapter in window 0.
3. From another terminal in the same checkout, start the watcher. Leave the serial keyboard idle.

```sh
export OMEGA_PORT=/dev/cu.usbserial-XXXX
./scripts/screen-port.sh ram_boot watch --sd
tail -f build/board-boot.log
```

4. Hold SW_RST while applying board power. Release as soon as the menu appears, typically within 2–3 seconds. **Holding reset while OpenWrt is running can erase its configuration.** The watcher chooses the command line and temporarily owns UART. Screen shows status during this step. The filtered console is saved in `build/serial-*.log`.
5. Look for `Read the kernel from SD` and `DEBIAN-BOOT-OK`, then use Screen. The helper can fall back to uploading the kernel over UART, which takes several minutes. Such a transfer does not establish that U-Boot could read the SD card. Resolve any SD error before considering an SPI update.

See [serial boot details](https://github.com/ELGLabs/OmegaPI/blob/main/docs/boot.md) for an existing OpenWrt extroot, an idle U-Boot prompt or the full UART transfer. A one-time boot must be repeated after a power cycle.

## Install the matched U-Boot

**Optional and experimental.** A failed SPI update can disable the UART menu and Web Recovery. A USB–UART adapter cannot restore a damaged bootloader on its own. The published bootloader is for the 128 MiB DDR2, 32 MiB SPI NOR profile only. Never flash a RAM diagnostic, a ZIP, an SD image or a Linux uImage as U-Boot.

Before proceeding, record the original model, RAM size, flash size and partition layout from the stock serial console. On OpenWrt use `cat /tmp/sysinfo/model` and `cat /proc/mtd`. Confirm the boot partition starts at zero and is exactly `00030000` bytes. Check the board's actual flash layout and Web Recovery size limit. Stop on any mismatch, including a 128 KiB upload limit.

Have a tested 3.3 V external SPI recovery method and a verified full backup of **this board**. Use the programmer's read mode to read the entire 32 MiB flash twice according to its wiring and power instructions. Compare the two files and store a private copy off the device.

```sh
test "$(wc -c < spi-first.bin)" -eq 33554432
cmp spi-first.bin spi-second.bin
shasum -a 256 spi-first.bin
test "$(wc -c < ../uboot/OmegaPI-uboot.bin)" -eq 196608
```

Stop if any check fails. The image covers only offsets `0x00000` through `0x2ffff`. It has erased-value padding after the monitor code. The environment, factory calibration and OpenWrt start at `0x30000`, `0x40000` and `0x50000` on this layout. Keep the backup private. Disconnect the programmer before normal operation.

### Onion Web Recovery

Follow [Onion's bootloader update procedure](https://documentation.onioniot.com/omega2-legacy/Doing-Stuff/Advanced/Bootloader-Flashing-Web-Recovery/) with the verified OmegaPI image. Web Recovery requires wired Ethernet and UART0. The procedure below is based on the vendor interface. The release tests emulate boot and do not perform a physical Web Recovery update.

1. Shut down cleanly, wait for `System halted` and switch off the board. Connect Ethernet directly to the computer. Configure the computer's wired interface as `192.168.8.100/24`. Keep the matching SD card in place.
2. Open UART0, hold SW_RST while powering on, release at the menu and choose **Start Web recovery mode** (usually `0`). Use the address printed by U-Boot, normally `http://192.168.8.8/`.
3. Select **uBoot Update** at the bottom of the page. Confirm the page explicitly identifies the bootloader. If it only offers Firmware Update or ART Update, stop.
4. Select only the extracted `uboot/OmegaPI-uboot.bin` from the verified set. Click **Update!** once. Keep power stable and leave the console alone until the board restarts. Restore the computer's Ethernet settings afterward.

## First boot

Apply power with SW_RST released. With the matched loader, no Mac command is needed. Expect `OmegaPI: booting Debian from SD`, a successful kernel checksum, Linux and then Debian. For the UART trial, the RAM loader starts the kernel instead.

- **Persistent** prompts for a new root password on UART0. Enter it twice and log in as `root`. The terminal hides typed characters.
- **RAM** opens a local root shell without a password on first use. Keep physical access restricted. Changes are lost on reboot.

```sh
cat /etc/debian_version
uname -r
readlink /proc/1/exe
cat /run/omega-origin
df -h /
omega status
omega-selftest
```

Expect Debian 12, Linux 7.4 and `/usr/sbin/init` as PID 1. Check for `Debian ext4 persistent root` before saving files. If you see `tmpfs upper`, you are using the temporary root. Wi-Fi and Ethernet start unconfigured. See [network and expansion hardware](https://github.com/ELGLabs/OmegaPI/blob/main/docs/peripherals.md).

## Recovery and updates

- **OpenWrt starts instead.** Check the serial log for `using stock SPI`. Confirm the card and bootloader have the same `monitor-pair.h` and recheck the card download. The same Debian version alone is insufficient.
- **Linux starts but cannot mount the root.** The U-Boot fallback ends when control reaches Linux. Check the matching SquashFS and the card before retrying.
- **Return to stock firmware.** Shut down with `sync && /usr/sbin/shutdown -h -H now`. After `System halted`, power off and put the original OpenWrt card back. At power-on, hold SW_RST only until the menu appears and select **Boot Omega2** with Enter. This selects the SPI system for that boot. Preserve its extroot card.
- **No bootloader output after an update.** Check power, UART wiring and settings. If SPI recovery is needed, use the verified backup from the same board and the external programmer. Avoid blind writes.
- **New release.** Keep the old card and backup. Test the new combination from RAM first. A pinned loader rejects an unrelated kernel even when the filenames look familiar.
