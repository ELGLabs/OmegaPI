# Serial boot reference

**Installing from a release?** Follow the [illustrated installation guide](install.md). It covers [one-time boot with a Mac](install.md#try-debian-over-uart) and [automatic boot with Web Recovery](install.md#install-u-boot-with-web-recovery).

Use this page to keep an existing OpenWrt card, transfer files over UART or diagnose a boot problem. The serial commands target Onion U-Boot 4.3.0.3 on a 128 MiB board. They leave the installed bootloader and its saved settings unchanged.

## Check the bootloader pairing

**Have several ZIPs with the same name?** [Download the offline checker](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/check-downloads.html). Open it in Chrome and select the original card and U-Boot ZIP files. It identifies exact public downloads through v0.7.0, even if they have been renamed. No files leave your computer. The checker cannot identify the monitor currently installed on your board.

For a v0.7.0 card, download the [Mac launcher](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-start.zip) and [setup guide](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/setup.html) from the release page. They contain the final archive sizes and SHA-256 values. The source tree contains the templates used before packaging.

Use the card from the same build as your OmegaPI bootloader. Compare **all three** values against the `monitor-pair.h` file supplied with the build. A console update leaves them unchanged. Two builds of the same Git revision can produce different kernels.

| Release | Boot set | Kernel bytes | Kernel CRC32 |
| --- | --- | ---: | --- |
| [v0.7.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.7.0) | `f0f24e3a0ed939df` | 4,350,115 | `70d73606` |
| [v0.6.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.6.0) | `13c9aa8ba83d14fd` | 4,339,199 | `a227b307` |
| [v0.5.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.5.0) | `0d0626979c9daf60` | 4,338,780 | `9abeeb84` |
| [v0.4.2](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.4.2) | `5f0c2999e583c173` | 4,073,947 | `eb17913d` |
| [v0.4.1](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.4.1) | `b53ff1c7b22f5fc1` | 4,073,422 | `16da6997` |
| [v0.3.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.3.0) | `e84b0492e3e4f356` | 4,073,723 | `f1dbbc1a` |
| [v0.2.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.2.0) | `70a5f87566e74260` | 4,073,795 | `cbd4aa4c` |
| [v0.1.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) | `bbdfc2e558a56b07` | 4,073,785 | `a5be437c` |

**Already running a custom build?** Keep the original boot files and [update only the console](console.md#update-a-persistent-card). The [custom board test](board-results.md#subsequent-automatic-boot-on-the-existing-card) used a v0.1.0 carrier with a newer kernel. Its boot set ID matches v0.1.0, but the kernel length and checksum differ. Keep the matching card with that monitor.

The [earlier hardware test](board-results.md#automatic-boot-from-power-on) used the original v0.1.0 pair. In the MIPS model that monitor starts OpenWrt with either v0.2.0 card. If your installed monitor matches a row above, the release link in that row has both the card images and their checksums.

## Watch an automatic SD boot

On a board that already has the [tested SD-first bootloader](board-results.md#automatic-boot-from-power-on), leave the matching card in place and SW_RST released. Open the UART0 console in Screen at 115200 8N1 before applying power. If Screen already owns the port, use that window. Leave the transfer helpers stopped. U-Boot should print `OmegaPI: booting Debian from SD`, followed by the kernel checksum, Linux and the Debian login or shell.

During a one-time transfer, the helper temporarily reads the UART stream itself. Screen displays progress messages. The helper records the filtered console in `build/serial-<timestamp>.log`. In another terminal, use `tail -f` with the path printed on the latest `UART log` line in `build/board-boot.log`. Once a normal boot has finished, `dmesg` can show the kernel messages. Only a console recording captures the preceding U-Boot messages.

## Prepare a matching set

For stock U-Boot, download `OmegaPI-boot-kit.zip` from the [same release as your card](https://github.com/ELGLabs/OmegaPI/releases) or use a [development build](build.md#development-builds). The serial helper loads Linux into RAM. Never use a firmware updater to install the Debian uImage.

1. Check out the revision recorded in the artifact's `REVISION` in a fresh directory. Extract the artifact directly into `out/`. You should see `out/SHA256SUMS`, not another directory under `out/`. Verify with `./scripts/verify-local.sh`.
2. On the first ext4 partition of the microSD card, create the directory `omegapi-bookworm` at its root. Copy the file from `out/debian12-mipsel.sqfs` as `debian12-<id>.sqfs` inside. Obtain the ID with `cut -c1-16 out/rootfs.sha256`. Do not write the archive or the kernel over a block device. The existing OpenWrt extroot and its data can stay in place.
3. Use the board's UART0 with an appropriate 3.3 V USB–UART adapter and a separate power supply. Check [Onion's serial console instructions](https://docs.onion.io/omega2-docs/connecting-to-the-omega-terminal.html). Keep the adapter attached while switching board power.

The SD path under an existing OpenWrt extroot is `/overlay/omegapi-bookworm/debian12-<id>.sqfs`. Older images can coexist on the same card. Leave any previous `debian12-mipsel.sqfs` file in place for its original matching kernel. A different root image requires its matching kernel.

## On the Mac

Open a dedicated Screen session in the first Terminal window at 115200 8N1, substituting the actual adapter name.

```sh
ls /dev/cu.*
screen /dev/cu.usbserial-XXXX 115200
```

Use a second terminal at the repository root. Set `OMEGA_PORT` there if several adapters are connected. These commands check the session without starting a transfer.

```sh
export OMEGA_PORT=/dev/cu.usbserial-XXXX
OMEGA_CHECK_ONLY=1 ./scripts/screen-port.sh ram_boot watch
```

Screen window 0 must be the selected device. Leave the keyboard idle during transfers. Choose exactly one entry point.

| Initial state | Command in the second Terminal |
| --- | --- |
| Board off, CH340 connected | `./scripts/screen-port.sh ram_boot watch` |
| U-Boot at the idle `Omega2 #` prompt | `./scripts/screen-port.sh ram_boot prompt` |
| Stock OpenWrt shell at `/`, SD extroot with matching image | `./scripts/screen-port.sh ram_boot halt-watch` |

The last mode checks the board profile, SD mount and SHA-256, then requests an orderly halt. Wait for `System halted` before disconnecting power from the module. If already at the U-Boot prompt, skip the power cycle.

With the board **off**, hold SW_RST/WPS_RST (GPIO38), apply power and release the button when the menu appears, typically 2–3 seconds. **Do not hold this button while OpenWrt runs.** It can trigger a [factory reset](https://docs.onion.io/omega2-docs/factory-reset.html). The tested firmware's button script used a five-second threshold. The host selects the command-line entry only after matching the menu text.

The wrapper returns as soon as Screen launches the transfer. Monitor progress with `tail -f build/board-boot.log`. The kernel transfer takes roughly eight minutes via the legacy monitor. Wait for `DEBIAN-BOOT-OK` before using the serial shell.


## Optional SD upload through OpenWrt

If you have no card reader, you can transfer the image once from the Mac through an idle, local OpenWrt root console at `/`. The helper expects the Omega2+ model string, the 128 MiB RAM profile, a read-write ext4 SD overlay at `/overlay`, an unused destination and at least 64 MiB free. Both ends must support a temporary 500000 baud link. The test transfers a short file to the board's temporary filesystem.

```sh
./scripts/screen-port.sh upload test 500000
tail -f build/transfer-test.log
```

After `COMPLETE`, stop following the log and send the full file.

```sh
./scripts/screen-port.sh upload send 500000
tail -f build/transfer-send.log
```

The host checks the SHA-256 of an existing partial transfer before resuming it. It checks each frame's CRC and the completed file's SHA-256 before renaming it. It refuses to replace an existing final image. Allow about 31 minutes at 500000 baud for a 59 MiB image. Keep the console idle and wait for `COMPLETE`.

### Reuse a previous root image

When an earlier content-addressed image is still on the card and you have the same file on the Mac, the following command can replace the full `upload send` step. Run the helper from the **new** build. Pass an absolute path to the previous local SquashFS.

```sh
./scripts/screen-port.sh upload delta 500000 /path/to/old/out/debian12-mipsel.sqfs
tail -f build/transfer-delta.log
```

The receiver verifies the previous image's SHA-256, opens it read-only and reconstructs the new image as a separate file. Each command copies one identical block or sends its contents over UART. The final SHA-256 must match before renaming. The old image and kernel stay in place. You still need space for the full new image. If interrupted, rerun the same command to validate the partial file and resume. A different image may share few blocks, so transfer time varies.

For this trial, use the matching new kernel with the normal serial RAM boot or upload its own versioned kernel below. An existing `omega.uimg` stays paired with its original root.

## Optional SD kernel

The stock Onion monitor can run a small SD reader from RAM. This avoids a full kernel upload on each trial. It still requires a manual boot-menu entry. The separate [SD-first fork](https://github.com/ELGLabs/omega2-bootloader) implements unattended SD boot in the normal power-on branch. The original monitor stays installed during this procedure.

1. Place your matched root on SD as above. Copy the matching `out/omega2s-7.4-ram.uImage` to `omegapi-bookworm/omega-<id>.uimg` on the same partition. Use the same 16-digit ID as the SquashFS. Alternatively, run `./scripts/screen-port.sh upload paired 500000` at the stock OpenWrt shell and wait for `COMPLETE` in `build/transfer-paired.log`. This checks the root hash first and never replaces an existing final file. The original unversioned `omega.uimg` is still supported as a fallback for its matching root and is the path used by the generic unattended monitor. Use `upload kernel 500000` only to place that default file if absent.
2. On v0.2.0 and later, copy only `sd-read.bin` from the same release’s `OmegaPI-uboot.zip` to `build/sd-read.bin`. Never pass `OmegaPI-uboot.bin` to the RAM loader. For v0.1.0, get the diagnostic from [the paired U-Boot revision](https://github.com/ELGLabs/omega2-bootloader/tree/b036a68) using `./omegapi/build.sh` in that repository or download its [Actions artifact](https://github.com/ELGLabs/omega2-bootloader/actions/runs/51692767154). Copy only `build/sd-read.bin` to `build/sd-read.bin` in the OmegaPI checkout. The host script checks its pinned SHA-256 before use.
3. Use `./scripts/screen-port.sh ram_boot halt-watch --sd` from a stock OpenWrt shell, or `./scripts/screen-port.sh ram_boot prompt --sd` at the original U-Boot prompt. Follow the power instructions above only after an orderly halt.
4. Check `build/board-boot.log` for `Read the kernel from SD`. The helper confirms the RAM CRC against your local image before booting. If the diagnostic reports an unsupported card or filesystem, the helper falls back to the serial kernel transfer. A CRC mismatch stops the trial.

The host supplies the expected ID to the RAM probe. This paired probe can read an otherwise clean, journalled OpenWrt extroot with `needs_recovery`. It reads the on-disk view without journal replay, just like the Linux `ro,noload` mount. No flag is cleared. The generic unattended monitor rejects a pending journal. The [optional pinned monitor build](https://github.com/ELGLabs/omega2-bootloader#select-a-versioned-debian-pair-at-build-time) can select a specific versioned kernel and validate its complete CRC against a value supplied at build time. One [cold boot on physical hardware](board-results.md#automatic-boot-from-power-on) has been verified. A failed bootloader update can disable UART recovery. Keep the original bootloader for serial trials. If a card fails these checks, leave it intact and use the serial RAM path. Never run a filesystem repair on a mounted card.

## Optional writable Debian installation

Use the [separate partition guide](persistent-root.md) before powering on. The serial helper releases the console after confirming PID 1. Follow [first login](install.md#first-boot) on UART or Wi-Fi.

## Confirm a native boot

Check `cat /run/omega-origin` first. A writable installation reports `Debian ext4 persistent root`. With `tmpfs upper`, changes disappear at reboot. From v0.3.0 onward, both modes start a WPA2 access point and SSH. The RAM image resets both passwords and its SSH host key every boot.

```sh
uname -r
cat /etc/debian_version
dpkg --print-architecture
readlink /proc/1/exe
cat /run/omega-origin
df -h /
```

Expect `7.4.0-omegapi`, a 12.x release, `mipsel` and `/usr/sbin/init`. In RAM mode, `cat /sys/block/loop0/ro` should return `1`. The kernel mounts the carrier with `ro,noload`, validates the SquashFS and builds a temporary OverlayFS root. The tested MT7688 boot used the SD card. The UART root fallback was verified in QEMU.

## Recovery and limitations

- Save anything you need elsewhere. Run `sync` then `/sbin/reboot` without pressing SW_RST. With the stock bootloader, the normal boot path starts OpenWrt. With the SD-first bootloader and matched card, it selects Debian again. If a test kernel stalls after shutdown, cycle board power once it is safe to do so.
- The U-Boot CLI on the tested board responds reliably at 119048 baud. Linux uses 115200. The helper changes the Mac's baud rate during the transition and restores the original settings on exit.
- U-Boot has a `bootm` command but can report `Unknown command 'loadb'`. For that monitor, the helper uses a 768-byte RAM receiver, checks the addresses and CRC32 of the receiver and kernel, then boots from RAM. Other U-Boot versions may support Kermit. Do not use flash recovery to load this image.
- A failed transmission can leave the device waiting at the U-Boot prompt. After the helper stops, confirm the prompt and retry with `ram_boot prompt`. Do not type into an active transfer.
- If the SD image is missing or fails validation, the initramfs requests the matching SquashFS over UART and holds it in RAM. This consumes additional memory and takes longer. The system may request a reboot if recovery fails.
- Read access was verified on one SDHC card. See the [Wi-Fi and Ethernet guide](peripherals.md#wi-fi-and-ethernet) for interface names and tests.
