# Third-party software and source availability

OmegaPI's original code and build recipes use the [GNU General Public License, version 2 only](LICENSE), SPDX identifier `GPL-2.0-only`. This choice allows the board-specific Linux changes to be distributed under the same terms as the kernel sources they modify.

## Linux and MMC support

- [ELGLabs/linux on OmegaPI](https://github.com/ELGLabs/linux/tree/OmegaPI) contains the downstream board drivers, device tree, configuration and test fixtures. Its base is [Linux v7.4](https://github.com/torvalds/linux/tree/v7.4). See [the pinned revision](scripts/linux.commit) and the kernel's `COPYING`, `LICENSES/` and individual SPDX identifiers.
- SD tuning, command handling and PWM clocks incorporate Shiji Yang's [OpenWrt ramips changes](https://github.com/openwrt/openwrt/tree/main/target/linux/ramips/patches-6.18). The [original patches with credits, dates and sign-offs](https://github.com/ELGLabs/OmegaPI/tree/66c982f/patches) remain in the project history. The MT7688 pad selection draws on the [OpenWrt SDXC report](https://github.com/openwrt/openwrt/issues/24221).
- The board's existing Onion U-Boot stays on the device. Its source and firmware are not part of the generated images. The optional compatibility test in `tests/onion-wire.py` uses a local copy of [Onion's bootloader source](https://github.com/OnionIoT/omega2-bootloader/tree/aa4d13314f6e2553d8aaf871acb6bd2643b32199). The RAM receiver in this repository is a standalone implementation.

## Wireless firmware

The build downloads the unmodified Ralink/MediaTek `mt7628_e1.bin` and `mt7628_e2.bin` files from [OpenWrt mt76](https://github.com/openwrt/mt76/tree/8ff5a5a13ace9dc7156bd53644243b30d9ef7df9/firmware). The [binary redistribution license](https://github.com/openwrt/mt76/blob/8ff5a5a13ace9dc7156bd53644243b30d9ef7df9/firmware/LICENSE) applies separately. Keep `LICENSE.ralink` with the images. This notice also ships inside the initramfs and at `/usr/share/doc/omegapi/LICENSE.ralink` on Debian. Upstream firmware is not distributed under the project's GPL license. Calibration data comes from the target board at runtime and is not included.

The OpenWrt board description and [Onion Arduino Dock 2 configuration](https://github.com/OnionIoT/arduino-dock/tree/master/arduino-dock-2) document the hardware wiring. The optional SD reader is distributed separately by [the U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) with its GPL source.

## Debian

Each Debian package retains its own license and copyright. See `/usr/share/doc/<package>/copyright` and `/usr/share/common-licenses/` in the image. The published source artifact contains matching source packages identified by the target dpkg database, including the Debian patches, upstream archives and .dsc files. It also includes a source snapshot of the build scripts and the full kernel source tree at the recorded kernel commit. The original v0.1.0 kit uses the upstream Linux tarball and the board changes from its matching OmegaPI source snapshot.

Source and binary artifacts are published on the same workflow run with the same retention period. Anyone redistributing these images should retain the matching sources, license texts and notices, and review the applicable licenses and [Debian's distribution guidance](https://www.debian.org/CD/vendors/legal). A later rebuild can resolve different versions.

Docker, QEMU, the temporary Malta guest kernel and the host toolchain are build or test tools. The board kernel and Debian filesystem are assembled by separate steps.
