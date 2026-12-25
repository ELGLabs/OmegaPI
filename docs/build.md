# Build and test

## Build graph

1. The [workflow](../.github/workflows/rootfs.yml) runs on Ubuntu 24.04 with read-only repository permissions. It installs QEMU and builds two Debian Bookworm Docker layers. The actions are pinned by commit.
2. [prepare.sh](../scripts/prepare.sh) verifies the Debian archive signature and runs the foreign first stage of debootstrap for little-endian MIPS. It downloads the Debian Malta kernel and matching modules for the emulator.
3. An offline MIPS guest configures packages in a disposable virtual disk. The guest sees only the 185 or so signed-archive package entries already fetched for that build, reducing emulated dependency scans. The guest writes the root archive to a second disk and unmounts it before shutdown. The host extracts the archive using debugfs. This requires neither a physical disk nor host binfmt registration.
4. [pack-root.sh](../scripts/pack-root.sh) configures SysV init, the local console, package manifests and a volatile development environment. The tar archive preserves numeric ownership and extended attributes. The board uses the XZ-compressed SquashFS. Inspect or customize the tarball in an empty Linux directory with GNU tar.
5. Linux 7.4 is verified against the SHA-256 pinned in [rebuild.sh](../scripts/rebuild.sh). The build enables FPU emulation for the MIPS 24KEc, SD, ext4, loop, SquashFS and OverlayFS. It embeds the device tree, initramfs, signed regulatory database and pinned MT7628 firmware. The firmware hashes and license are checked by [fetch-firmware.sh](../scripts/fetch-firmware.sh). The receiver and kernel are paired with the generated root image.
6. The offline smoke test boots the same SquashFS using an emulated 24KEc with 128 MiB RAM and a Debian Malta kernel. It checks that Debian reaches a console with SysV init as PID 1, then runs `omega-selftest` to validate the Python bindings, board utilities, firmware files and AVRDUDE programmer definition. The board uses the MT7688 uImage, which is separately checked for type, checksums, load address, device tree and initramfs.
7. [qemu-radio.sh](../scripts/qemu-radio.sh) creates a test-only initrd with two Linux `mac80211_hwsim` radios. [qemu-radio.py](../tests/qemu-radio.py) exercises the AP and station helpers in separate network namespaces. It generates an ephemeral key in the guest, checks DHCP and a ping across the simulated radio link, then stops both sides and checks that configuration files are gone. The guest has no host network adapter. This test is independent of the physical MT7688 driver.
8. A second, isolated Linux 7.4 Malta build runs the [GPIO test](../tests/gpio-sim.sh). Only the simulator uses the [Linux gpio-sim driver](https://docs.kernel.org/admin-guide/gpio/gpio-sim.html) with a label and offset matching bank 0. It exercises line direction, value changes, release and protected-pin rejection. A [test-only peripheral](../tests/avr-sim.h) responds to the actual AVRDUDE GPIO bit stream using the [ATmega328P serial programming instructions](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7810-Automotive-Microcontrollers-ATmega328P_Datasheet.pdf#page=256). It checks a missing Dock, a wrong chip signature, the expected signature, backup to Intel HEX, verification against known data, refusal to overwrite an existing backup and release of all four lines. No write commands are implemented in the model. It cannot validate electrical timing or level shifting. The same guest registers [virtual I²C and SPI targets](../tests/bus-sim.c) for the [Python adapter test](../tests/omega-buses.py). It checks I²C register and raw writes, a repeated-start read, SPI CS1 write-then-read and GPIO input/output. The board kernel has no simulator.
9. The workflow builds a separate, pristine USB partition image. [qemu-disk.py](../tests/qemu-disk.py) runs with a disposable copy in a guest with no network. It checks a mismatched UUID, the first-login flow and the survival of a test file and login across a reboot, and restoration and removal of a saved WPA2 AP on a virtual radio. The copy is discarded. Only the pristine image with a locked account is packaged.
10. Pushes to `main` that affect the build and manual dispatches publish artifacts. Pull requests build and test without publishing. Source bundles are uploaded before binary artifacts. The workflow requires no repository secrets, has no release permission and never connects to physical hardware.

## Files worth changing

| Goal | File |
| --- | --- |
| Select target packages | [scripts/prepare.sh](../scripts/prepare.sh) |
| Adjust the Debian root or timezone | [scripts/pack-root.sh](../scripts/pack-root.sh) |
| Change the serial development console | [src/console](../src/console) |
| Configure SD and serial pins | [src/omega-sd.dtsi](../src/omega-sd.dtsi) |
| Inspect the MT7688 driver changes | [scripts/prepare-mmc.sh](../scripts/prepare-mmc.sh) |
| Update the board tools | [src/omega.py](../src/omega.py) |
| Inspect the read-only factory provider | [src/omega-factory.c](../src/omega-factory.c) |
| Check the GPIO, SPI and wireless changes | [scripts/prepare-hardware.sh](../scripts/prepare-hardware.sh) |
| Select built-in kernel features | [scripts/configure-kernel.sh](../scripts/configure-kernel.sh) |
| Build a separate writable root | [scripts/make-disk-root.sh](../scripts/make-disk-root.sh) and [src/persistent.h](../src/persistent.h) |
| Inspect the SD, loop and overlay handoff | [src/init.c](../src/init.c) |

Use `./scripts/rebuild.sh all` for a clean build. Logs stay in the generated directory, under `build/`. To rebuild only the kernel for an existing root, first verify the files in `out/`, then run `./scripts/rebuild.sh kernel`. A kernel-only rebuild uses the supplied root and skips the QEMU package bootstrap.

The rootfs build tracks the signed Bookworm main archive. Exact package versions are recorded in each run. Timestamps, build IDs and package updates can change hashes between runs. Keep the kernel and root image paired. Do not overwrite a tested root image with an unrelated CI artifact.

For local validation use `./scripts/verify-local.sh` after extracting a binary artifact into `out/`. The serial tests run against simulated transcripts and do not send data to a device. The optional upstream compatibility check and UART fallback simulation require the additional source and emulator build trees described by their respective scripts.
