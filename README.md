# OmegaPI

Debian 12 Bookworm (`mipsel`) and [Linux 7.4](https://github.com/ELGLabs/linux/tree/OmegaPI) for Onion Omega2+ and Omega2S+ boards with 128 MiB RAM and 32 MiB flash.

## [Install Debian on your Omega](docs/install.md)

**New to Linux?** [Download the setup guide](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/setup.html) and open it in your browser. Choose English or Tiếng Việt. It checks your board choice and the v0.7.0 card ZIP locally. [Mac users can try Debian without Git or Screen](docs/install.md#start-on-a-mac).

1. [Write Debian to a spare microSD card](docs/install.md#prepare-the-card) (4 GB or larger).
2. [Try Debian over USB serial](docs/install.md#try-debian-over-uart). This leaves the original bootloader in place.
3. Optional — [Install U-Boot for automatic startup](docs/install.md#install-u-boot-with-web-recovery). Requires wired Ethernet and a way to recover the flash.

**[Download v0.7.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.7.0)** · [Persistent card](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-persistent.img.zip) · [RAM card](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-ram.img.zip) · [U-Boot](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-uboot.zip)

Keep the bootloader and card from the same release. [Check the two ZIP files offline](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/check-downloads.html) before writing.

## [First login](docs/install.md#first-boot)

Join **`Omega-XXXX`** with **`12345678`**. Run `ssh root@192.168.3.1` and enter **`onioneer`**.

**Change both public passwords immediately.** Follow the root password prompts, reconnect, then run `omega wifi passwd`. Use the Persistent card to keep your changes.

Open the [web console](docs/console.md) at **https://192.168.3.1/** after setting your password. Use [Wi-Fi](docs/console.md#share-your-routers-internet-connection) to share your router’s connection.

**Already running Debian?** [Download the updater](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-update.zip) and [update in place](docs/update.md) on a supported Persistent card.

Open **GPIO Tool** and choose the Dock printed on your board. [Pinouts and examples](docs/docks.md) · `omega dock info`

## Documentation

[OnionOS on Debian](docs/native.md) · [0.3.4 guide](docs/onion-0.3.4.md) · [Build](docs/build.md) · [Serial boot](docs/boot.md) · [Hardware](docs/peripherals.md) · [Storage](docs/persistent-root.md) · [Board tests](docs/board-results.md)

[GPL-2.0-only](LICENSE) · [Third-party notices](THIRD_PARTY.md)
