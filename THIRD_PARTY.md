# Third-party software and source availability

OmegaPI's original code and build recipes use the [GNU General Public License, version 2 only](LICENSE), SPDX identifier `GPL-2.0-only`. This choice allows the board-specific Linux changes to be distributed under the same terms as the kernel sources they modify.

## Linux and MMC support

- [Linux 7.4](https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.4.tar.xz) provides the kernel, the Omega2+ device tree and the nolibc headers. Consult its `COPYING`, `LICENSES/` and individual SPDX identifiers. The [kernel licensing rules](https://docs.kernel.org/process/license-rules.html) describe the syscall exception. The build validates the tarball hash before extraction.
- The three patches in [patches/](patches/) come from [OpenWrt's ramips 6.18 patch set](https://github.com/openwrt/openwrt/tree/main/target/linux/ramips/patches-6.18). They are Linux driver changes by Shiji Yang. Original authorship, dates and sign-offs are retained. The build adjusts patch context for Linux 7.4. The project also configures the MT7688 digital SD pads, drawing on the [OpenWrt SDXC report](https://github.com/openwrt/openwrt/issues/24221).
- The board's existing Onion U-Boot stays on the device. Its source and firmware are not part of the generated images. The optional compatibility test in `tests/onion-wire.py` uses a local copy of [Onion's bootloader source](https://github.com/OnionIoT/omega2-bootloader/tree/aa4d13314f6e2553d8aaf871acb6bd2643b32199). The RAM receiver in this repository is a standalone implementation.

## Debian

Each Debian package retains its own license and copyright. See `/usr/share/doc/<package>/copyright` and `/usr/share/common-licenses/` in the image. The published source artifact contains matching source packages identified by the target dpkg database, including the Debian patches, upstream archives and .dsc files. It also includes the upstream Linux tarball and a source snapshot of the build scripts, changes and device tree at the artifact's commit.

Source and binary artifacts are published on the same workflow run with the same retention period. Anyone redistributing these images should retain the matching sources, license texts and notices, and review the applicable licenses and [Debian's distribution guidance](https://www.debian.org/CD/vendors/legal). A later rebuild can resolve different versions.

Docker, QEMU, the temporary Malta guest kernel and the host toolchain are build or test tools. The board kernel and Debian filesystem are assembled by separate steps.
