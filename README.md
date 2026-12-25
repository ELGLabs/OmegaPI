# OmegaPI

Debian 12 Bookworm (`mipsel`) and [Linux 7.4](https://github.com/ELGLabs/linux/tree/OmegaPI) for Onion Omega2+ and Omega2S+ boards with 128 MiB RAM and 32 MiB flash.

## [Install Debian on your Omega](docs/install.md)

1. [Write Debian to a spare microSD card](docs/install.md#prepare-the-card) (4 GB or larger).
2. [Try Debian over USB serial](docs/install.md#try-debian-over-uart). This leaves the original bootloader in place.
3. Optional — [Install U-Boot for automatic startup](docs/install.md#install-u-boot-with-web-recovery). Requires wired Ethernet and a way to recover the flash.

**[Download v0.2.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.2.0)** · [Persistent card](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-persistent.img.zip) · [RAM card](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-ram.img.zip) · [U-Boot](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-uboot.zip)

**Already have OmegaPI U-Boot?** Use the card from the same release. If you installed v0.1.0, keep the [v0.1.0 card](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0). Power on with Reset released and [log in](docs/install.md#first-boot).

## Documentation

[Build](docs/build.md) · [Serial boot](docs/boot.md) · [Hardware](docs/peripherals.md) · [Storage](docs/persistent-root.md) · [Board tests](docs/board-results.md)

[GPL-2.0-only](LICENSE) · [Third-party notices](THIRD_PARTY.md)
