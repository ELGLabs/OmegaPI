# OmegaPI

Debian 12 Bookworm (`mipsel`) and [Linux 7.4](https://github.com/ELGLabs/linux/tree/OmegaPI) for the Onion Omega2+ and Omega2S+.

128 MiB RAM · 32 MiB SPI NOR · microSD

## Quick start

**Stock U-Boot** requires a [serial boot](docs/boot.md#prepare-a-matching-set).
For [SD-first U-Boot](https://github.com/ELGLabs/omega2-bootloader), [check compatibility](docs/boot.md#check-the-bootloader-pairing) and choose an image.

| [Download v0.1.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.1.0) | First boot |
| --- | --- |
| [Persistent](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/OmegaPI-bbdfc2e558a56b07-persistent.img.zip) | Set a root password. Changes persist on the card. |
| [RAM](https://github.com/ELGLabs/OmegaPI/releases/download/v0.1.0/OmegaPI-bbdfc2e558a56b07-ram.img.zip) | UART opens a passwordless root shell. Changes vanish on reboot. |

1. Extract the `.img` and write it to a spare microSD card (4 GB or larger) with [Etcher](https://etcher.balena.io/). **This erases the card.**
2. Insert the card with power off. Connect UART0 at `115200 8N1`.
3. Power on with `SW_RST` released. Run `omega status` to check the board.

## Documentation

[Build from source](docs/build.md) · [Hardware](docs/peripherals.md) · [Storage](docs/persistent-root.md) · [Board tests](docs/board-results.md)

[GPL-2.0-only](LICENSE) · [Third-party notices](THIRD_PARTY.md)
