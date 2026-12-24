# One-time serial boot

This guide targets the **128 MiB MT7688** board, the original Onion 4.3.0.3 U-Boot and a macOS host. Back up the SD card before changing its contents. No firmware update or change to the saved U-Boot environment is required.

## Prepare a matching set

1. Check out the revision recorded in the artifact's `REVISION` in a fresh directory. Extract the artifact directly into `out/`. You should see `out/SHA256SUMS`, not another directory under `out/`. Verify with `./scripts/verify-local.sh`.
2. On the first ext4 partition of the microSD card, create the directory `omegapi-bookworm` at its root. Place `debian12-mipsel.sqfs` inside. Do not write the archive or the kernel over a block device. The existing OpenWrt extroot and its data can stay in place.
3. Use the board's UART0 with an appropriate 3.3 V USB–UART adapter and a separate power supply. Check [Onion's serial console instructions](https://docs.onion.io/omega2-docs/connecting-to-the-omega-terminal.html). Keep the adapter attached while switching board power.

The SD path under an existing OpenWrt extroot is `/overlay/omegapi-bookworm/debian12-mipsel.sqfs`. If a previous build already exists, preserve it separately on the host and use its original matching kernel. A different root image requires its matching kernel.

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

The wrapper returns as soon as Screen launches the transfer. Monitor progress with `tail -f build/board-boot.log`. The kernel transfer takes roughly five minutes via the legacy monitor. Wait for `DEBIAN-BOOT-OK` before using the serial shell.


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

The host checks the SHA-256 of an existing partial transfer before resuming it. It checks each frame's CRC and the completed file's SHA-256 before renaming it. It refuses to replace an existing final image. The physical test took about 17 minutes for the SD transfer.

## Confirm a native boot

```sh
uname -r
cat /etc/debian_version
dpkg --print-architecture
readlink /proc/1/exe
cat /run/omega-origin
cat /sys/block/loop0/ro
df -h /
```

Expect `7.4.0-omegapi`, a 12.x release, `mipsel`, `/usr/sbin/init`, and a read-only loop device. The origin file distinguishes an SD-backed boot from the optional in-memory UART fallback. The kernel mounts the carrier with `ro,noload`, validates the SquashFS, and builds a temporary OverlayFS root. The tested MT7688 boot used the SD card. The UART root fallback was verified in QEMU.

## Recovery and limitations

- Save anything you need elsewhere. Run `sync` then `/sbin/reboot` without pressing SW_RST to return to the default firmware. Do not start the RAM loader. If a test kernel stalls after shutdown, cycle board power once it is safe to do so.
- The U-Boot CLI on the tested board responds reliably at 119048 baud. Linux uses 115200. The helper changes the Mac's baud rate during the transition and restores the original settings on exit.
- U-Boot has a `bootm` command but can report `Unknown command 'loadb'`. For that monitor, the helper uses a 768-byte RAM receiver, checks the addresses and CRC32 of the receiver and kernel, then boots from RAM. Other U-Boot versions may support Kermit. Do not use flash recovery to load this image.
- A failed transmission can leave the device waiting at the U-Boot prompt. After the helper stops, confirm the prompt and retry with `ram_boot prompt`. Do not type into an active transfer.
- If the SD image is missing or fails validation, the initramfs requests the matching SquashFS over UART and holds it in RAM. This consumes additional memory and takes longer. The system may request a reboot if recovery fails.
- Read access was verified on one SDHC card. Flash, onboard networking, unattended boot and persistent Debian writes are outside this trial.
