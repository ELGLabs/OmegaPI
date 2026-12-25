# OmegaPI

Debian 12 Bookworm (`mipsel`) and [Linux 7.4](https://github.com/ELGLabs/linux/tree/OmegaPI) for the Onion Omega2+ and Omega2S+.

128 MiB RAM · 32 MiB SPI NOR · microSD

## Quick start

**[Install U-Boot and Debian](docs/install.md)** · [Releases](https://github.com/ELGLabs/OmegaPI/releases)

| Download | Use |
| --- | --- |
| [Persistent](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-persistent.img.zip) | Keep files on SD. Set a root password at first boot. |
| [RAM](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-ram.img.zip) | Temporary root shell over UART without a password. |
| [U-Boot](https://github.com/ELGLabs/OmegaPI/releases/download/v0.2.0/OmegaPI-uboot.zip) | Matching experimental bootloader, RAM reader and source. |

1. Write one extracted `.img` to a spare microSD card (4 GB or larger). **This erases the card.**
2. Connect UART0 at `115200 8N1`. With stock U-Boot, [try Debian without flashing](docs/install.md#try-debian-over-uart).
3. With matching SD-first U-Boot, power on with `SW_RST` released. Run `omega status`.

Keep files from one release together. Boards pinned to [v0.1.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) need that card.

## Documentation

[Build](docs/build.md) · [Hardware](docs/peripherals.md) · [Storage](docs/persistent-root.md) · [Board tests](docs/board-results.md)

[GPL-2.0-only](LICENSE) · [Third-party notices](THIRD_PARTY.md)
