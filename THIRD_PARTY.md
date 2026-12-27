# Third-party software and source availability

OmegaPI's original code and build recipes use the [GNU General Public License, version 2 only](LICENSE), SPDX identifier `GPL-2.0-only`. This choice allows the board-specific Linux changes to be distributed under the same terms as the kernel sources they modify.

## Linux and MMC support

- [ELGLabs/linux on OmegaPI](https://github.com/ELGLabs/linux/tree/OmegaPI) contains the downstream board drivers, device tree, configuration and test fixtures. Its base is [Linux v7.4](https://github.com/torvalds/linux/tree/v7.4). See [the pinned revision](scripts/linux.commit) and the kernel's `COPYING`, `LICENSES/` and individual SPDX identifiers.
- SD tuning, command handling and PWM clocks incorporate Shiji Yang's [OpenWrt ramips changes](https://github.com/openwrt/openwrt/tree/main/target/linux/ramips/patches-6.18). The [original patches with credits, dates and sign-offs](https://github.com/ELGLabs/OmegaPI/tree/v0.1.0/patches) remain in the project history. The MT7688 pad selection draws on the [OpenWrt SDXC report](https://github.com/openwrt/openwrt/issues/24221).

## U-Boot

The [OmegaPI U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) builds on [Onion's U-Boot](https://github.com/OnionIoT/omega2-bootloader). The separate `OmegaPI-uboot.zip` contains the SPI image, RAM diagnostic, source tree, build recipes, `LICENSE` and `COPYING`. Keep those files together when redistributing. The source archive excludes the unused vendor compiler archive and optional Java minifier. The pinned commit is recorded in [scripts/uboot.commit](scripts/uboot.commit). The project uses Debian's MIPS compiler. The SD images and UART helpers leave the installed bootloader unchanged.

## Wireless firmware

The [build inputs](scripts/firmware/) include the unmodified Ralink/MediaTek `mt7628_e1.bin` and `mt7628_e2.bin` files from [OpenWrt mt76](https://github.com/openwrt/mt76/tree/8ff5a5a13ace9dc7156bd53644243b30d9ef7df9/firmware). The [binary redistribution license](https://github.com/openwrt/mt76/blob/8ff5a5a13ace9dc7156bd53644243b30d9ef7df9/firmware/LICENSE) applies separately. Keep `LICENSE.ralink` with the images. This notice also ships inside the initramfs and at `/usr/share/doc/omegapi/LICENSE.ralink` on Debian. Upstream firmware is not distributed under the project's GPL license. Calibration data comes from the target board at runtime and is not included.

The OpenWrt board description and [Onion Arduino Dock 2 configuration](https://github.com/OnionIoT/arduino-dock/tree/master/arduino-dock-2) document the hardware wiring.

## Console and Wi-Fi command tools

The image includes separate executables with their own licenses.

- The [Onion expansion libraries](src/expansion/README.md), their bindings and the expansion command frontend are separate AGPL-3.0-only components. See [the expansion license](src/expansion/COPYING) and the individual SPDX notices. The ADS1115 reader is an OmegaPI implementation under the same license.

- [ELGLabs/Onion-Console](https://github.com/ELGLabs/Onion-Console/tree/OmegaPI) is an independent Debian port of [Onion Console](https://github.com/OnionIoT/Onion-Console), with upstream app manifests, original SVG icons and an offline illustrated background. Manrope and Baloo 2 retain their SIL Open Font License notices. The port uses AGPL-3.0-only. The console offers its corresponding source and license on the sign-in page and the launcher. The xterm.js and Fit addon builds retain the MIT notices alongside their JavaScript. The terminal stylesheet adds a visible focus ring.
- [ELGLabs/wifi-manager](https://github.com/ELGLabs/wifi-manager/tree/OmegaPI) ports the command interface of [Onion Wi-Fi Manager](https://github.com/OnionIoT/wifi-manager) to Debian under GPL-3.0-only. It communicates with OmegaPI using a subprocess.
- [CodeMirror 5](https://github.com/codemirror/codemirror5) and the language modes are distributed under the MIT license. The console includes the license in `codemirror-LICENSE.txt`. The dependency lock identifies the source release.
- Both full fork archives and revision files are in the source bundle. The image includes the fork licenses in `/usr/share/doc/omegapi/`. Python runtime packages are recorded in the Debian package list. No legacy Polymer dependencies or proprietary OnionOS bundles are served.

## Dock profiles and Arduino example

The [pin tables](src/omega_docks.py) are available under GPL-2.0-only or AGPL-3.0-only. The console source download includes the same tables as the hardware CLI. [Pinouts and control sequences](docs/docks.md) reference Onion's Omega2 documentation and schematics. The optional Arduino example is GPL-2.0-only. CI compiles it against the AVR core for testing. The released images contain no compiled Arduino firmware.

## Debian

Each Debian package retains its own license and copyright. See `/usr/share/doc/<package>/copyright` and `/usr/share/common-licenses/` in the image. The published source artifact contains matching source packages identified by the target dpkg database, including the Debian patches, upstream archives and .dsc files. It also includes a source snapshot of the build scripts and the full kernel source tree at the recorded kernel commit. The original v0.1.0 kit uses the upstream Linux tarball and the board changes from its matching OmegaPI source snapshot.

Source and binary artifacts are published on the same workflow run with the same retention period. Anyone redistributing these images should retain the matching sources, license texts and notices, and review the applicable licenses and [Debian's distribution guidance](https://www.debian.org/CD/vendors/legal). A later rebuild can resolve different versions.

Docker, QEMU, the temporary Malta guest kernel and the host toolchain are build or test tools. The board kernel and Debian filesystem are assembled by separate steps.
