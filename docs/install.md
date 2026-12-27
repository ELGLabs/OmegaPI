# Install Debian on your Omega

Debian lives on the **microSD card**. U-Boot is the program on your Omega that decides whether to start Debian or OpenWrt.

You need an **Omega2+ or Omega2S+** (128 MiB RAM, 32 MiB flash), a spare microSD card (4 GB or larger), a card reader and a USB serial connection to UART0.

**Prefer a walkthrough?** [Save this small HTML guide](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/setup.html) and open it in your browser. It works in English and Vietnamese. The guide checks the v0.6.0 ZIP on your computer. You choose the target card in Etcher. You can also [follow the Vietnamese instructions](install.vi.md).

| I want to… | Follow these steps |
| --- | --- |
| Try Debian with just a Mac and UART | [Prepare the card](#prepare-the-card) → [Start Debian](#try-debian-over-uart) → [Log in](#first-boot) |
| Start Debian automatically | Try Debian first, then [install U-Boot over Ethernet](#install-u-boot-with-web-recovery). |
| Update the console on v0.3.0, v0.4.1, v0.4.2 or v0.5.0 Persistent | [Update the existing board](console.md#update-a-persistent-card) without rewriting the card or bootloader. |
| Try new console features on a v0.6.0 Persistent card | Use the [Mac updater](console.md#use-the-mac-updater) with a verified development bundle. Keep the existing card and bootloader. |
| Replace a card after installing U-Boot | [Prepare a card](#prepare-the-card) from the **same release** → [Log in](#first-boot) |

> [!IMPORTANT]
> **Already installed an earlier U-Boot?** Keep that release’s card for automatic boot. A newer card can send you back to OpenWrt. To try v0.6.0, use a spare card and [start it over UART](#try-debian-over-uart).

## Prepare the card

### 1. Download Debian

These steps use [v0.6.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.6.0). For another release, use its files and tag throughout. Choose **one** image and unzip it.

- [OmegaPI-persistent.img.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-persistent.img.zip) — **Recommended.** Saves files and packages.
- [OmegaPI-ram.img.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-ram.img.zip) — Temporary. Changes disappear at restart.

<details>
<summary>Check the extracted image before writing it</summary>

Save [SHA256SUMS](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/SHA256SUMS) and [IMAGES.sha256](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/IMAGES.sha256) beside the `.img` in Downloads. On your Mac, run these commands.

```sh
cd ~/Downloads
grep '  IMAGES[.]sha256$' SHA256SUMS | shasum -a 256 -c -
shasum -a 256 --ignore-missing -c IMAGES.sha256
```

Look for `OK` beside both `IMAGES.sha256` and your chosen `.img`. Stop on any error.

</details>

### 2. Write the card

1. Set the original OpenWrt card aside. Insert the spare card in your computer.
2. Open [balenaEtcher](https://etcher.balena.io/) → **Flash from file** → choose the extracted `.img`.
3. Click **Select target**. Check the card's name and capacity. **The next step erases this drive.**
4. Click **Flash!** and wait for validation. If macOS asks to initialize the card, click **Ignore**.
5. Eject the card and insert it into the **powered-off** Omega.

### 3. Connect UART0

Use UART0 on your dock. If you have a separate USB serial adapter such as a CH340, set it to **3.3 V logic** and connect these three wires.

```text
USB adapter          Omega
TX  ───────────────▶ RX0
RX  ◀─────────────── TX0
GND ──────────────── GND
```

Leave the adapter’s VCC pin disconnected. Power the Omega separately.

**Already using the matching public v0.6.0 U-Boot?** Skip the helper and [turn on the board](#first-boot). Otherwise choose the Mac helper or the manual Screen instructions below.

## Start on a Mac

This helper is on the development branch. It starts the **public v0.6.0 card** once without writing the bootloader. Use it only with that card. An older or custom boot set needs its own files.

1. Leave the board off with the prepared card inserted. Connect the serial adapter. Quit Screen and any app using the adapter.
2. [Download the helper and source folder](https://github.com/ELGLabs/OmegaPI/archive/refs/heads/main.zip). Extract the ZIP and open `OmegaPI-main`. You need [Python 3.9 or newer](https://www.python.org/downloads/macos/).
3. Open **Start OmegaPI.command**. It checks the two original ZIP files in Downloads and downloads missing files from GitHub (about 175 MiB). Leave them zipped. If a file fails verification, move that file aside and try again. If macOS blocks the launcher, use the manual instructions below.
4. Check the serial port and press Enter. Wait for **Listening**. Hold SW_RST while powering on and release it after 2–3 seconds. Do not touch Reset if OpenWrt is running. The helper tries to read the kernel from the card, then uses UART if needed. A serial transfer can take about ten minutes.
5. The helper waits for a 128 MB DRAM line before sending any boot command. If that line is missing, check your model and start listening before powering on. A 64 MB module needs a different image.
6. When it reports the root type and releases the port, [connect to the Omega Wi-Fi](#connect-over-wi-fi). If you expected Persistent and it says RAM, check the card before storing any files.

To check already downloaded ZIPs without a board, run `python3 -IB scripts/first_start.py --check` from the extracted directory. To run with Vietnamese prompts, use `python3 -IB scripts/first_start.py --vi`. Neither mode writes the computer’s drives as raw disks. The serial mode boots into RAM and reads the microSD. The Persistent image writes its normal data on that card.

## Manual serial console

In **Terminal 1** on your Mac, run `ls /dev/cu.*` before and after plugging in the adapter. Replace `/dev/cu.usbserial-XXXX` with the new port in every command.

```sh
screen /dev/cu.usbserial-XXXX 115200
```

Leave Screen open (115200, 8N1, flow control off). A blank window is normal while the board is off.

**Already installed OmegaPI U-Boot from this release?** [Go to first boot](#first-boot). Otherwise leave the board off.

## Try Debian over UART

Start Debian once without changing U-Boot or OpenWrt. No Ethernet needed.

### 1. Set up your Mac once

Save [OmegaPI-boot-kit.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-boot-kit.zip) and [OmegaPI-uboot.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-uboot.zip) in **Downloads**. Keep both files zipped.

Open **Terminal 2** on your Mac. Run this once with Git and Python 3 installed. Git creates `Downloads/OmegaPI`. Stop on any error.

```sh
cd ~/Downloads
git clone https://github.com/ELGLabs/OmegaPI.git
cd OmegaPI
git checkout -q v0.6.0
unzip -q ../OmegaPI-boot-kit.zip -d out
unzip -q ../OmegaPI-uboot.zip -d uboot
./scripts/verify-local.sh
python3 scripts/uboot_bundle.py ../OmegaPI-uboot.zip out uboot
mkdir -p build
cp uboot/sd-read.bin build/
```

Look for `All local checks passed` and a message verifying U-Boot with `196608 bytes including erased padding`. Nothing has been written to the board.

### 2. Start Debian

In **Terminal 2**, replace `/dev/cu.usbserial-XXXX` with the port from Terminal 1.

```sh
cd ~/Downloads/OmegaPI
export OMEGA_PORT=/dev/cu.usbserial-XXXX
./scripts/screen-port.sh ram_boot watch --sd
tail -n 3 -F build/board-boot.log
```

1. Wait for a new `Listening for physical SW_RST boot menu` line.
2. Hold **SW_RST** (or **WPS_RST**) and power on. Release it at the menu, usually after 2–3 seconds. **Holding Reset while OpenWrt runs can erase your settings.**
3. The helper selects **1** for you. Do not type. Watch Terminal 2 for `Read the kernel from SD`, then `DEBIAN-BOOT-OK`.
4. Press **Ctrl+C in Terminal 2** to stop watching the log. Return to **Terminal 1**.

Next time, [open Screen](#manual-serial-console) and repeat [Start Debian](#2-start-debian).

## First boot

With matching U-Boot, power on with Reset released. If you started Debian over UART, leave the board on. Wi-Fi starts automatically on both images.

> [!WARNING]
> **Set up your board in a trusted location.** The initial passwords are public. Anyone nearby could sign in first. Change both passwords immediately.

### Connect over Wi-Fi

1. Join **`Omega-XXXX`**. Replace `XXXX` with the last four characters of the Wi-Fi MAC on your Omega. The password is **`12345678`**. If your computer reports no Internet, stay connected.
2. Open a terminal on your computer and run `ssh root@192.168.3.1`. The first connection may take a moment while the board creates its SSH host key.
3. Verify the host fingerprint. If you use UART instead, type `root` at `omegapi login:`. Both methods use the same root account.

| Prompt | What to enter |
| --- | --- |
| `Password:` | `onioneer` |
| `Current password:` | `onioneer` again |
| `New password:` | A new, private root password |
| `Retype new password:` | Repeat your new password |

Nothing appears while you type. If SSH closes after the change, run `ssh root@192.168.3.1` again with your **new** password.

### Change the Wi-Fi password

At the Debian prompt, run `omega wifi passwd`. Enter a different passphrase twice (8–63 printable ASCII characters). Wait for the access point to restart, then rejoin `Omega-XXXX` with the new Wi-Fi password. If needed, forget the old network on your computer first.

Open the [web console](console.md) at **https://192.168.3.1/**. Compare the certificate with `omega-web fingerprint` before signing in with your new root password. You can use Terminal, edit files, manage Wi-Fi and control the board. For the familiar Onion Wi-Fi menu, run `wifisetup`.

**Persistent** keeps both passwords and the SSH host key. **RAM** and a fallback to RAM restore the public defaults and create a new SSH host key at each boot. On UART, run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` to check the fingerprint before accepting a new key.

### Check the board

```sh
cat /etc/debian_version
cat /run/omega-origin
omega status
```

Expect Debian `12.x`. With `Debian ext4 persistent root`, changes are saved. With `tmpfs upper`, they vanish on reboot. Next, [connect to your router or use GPIO](https://github.com/ELGLabs/OmegaPI/blob/main/docs/peripherals.md).

**Only have UART? You’re done.** [Having trouble?](#troubleshooting)

<a name="install-the-matched-u-boot"></a>

## Install U-Boot with Web Recovery

This optional step makes Debian start without a computer. It replaces the bootloader in internal flash.

> [!WARNING]
> A failed flash can disable the serial menu and Web Recovery. A CH340 alone cannot repair it. Proceed only with **wired Ethernet**, a **verified flash backup** and a **working 3.3 V SPI programmer**. The v0.6.0 bootloader has only been tested in emulation.

### 1. Check before you flash

1. Check the [UART log](#2-start-debian) for **both** `Read the kernel from SD` and `DEBIAN-BOOT-OK`. If either is missing, stop.
2. In Debian, run `sync && /usr/sbin/shutdown -h -H now`. Wait for `System halted` and switch off the board.
3. Confirm that the boot partition and the installed Web Recovery both support **192 KiB**. Stop if the limit is 128 KiB or unknown.

<details>
<summary>Check the flash layout and make a backup</summary>

If you need to check the model or partitions, boot OpenWrt with the original card and run these commands on the board.

```sh
cat /tmp/sysinfo/model
cat /proc/mtd
```

Look for `mtd0: 00030000` (192 KiB) and confirm the boot partition starts at offset zero. Check the upload limit for your **installed** bootloader separately. [Some versions only accept 128 KiB](https://github.com/ELGLabs/omega2-bootloader/blob/0ee7d63797a7425095e9e56672ea9ce8f3a7fb8e/README.md#L137-L141). Shut down OpenWrt with `sync && halt`, wait for `System halted` and remove board power.

Follow your programmer's instructions to read this board's entire 32 MiB flash twice. Save both files privately. On your computer, in the folder containing them, run these commands.

```sh
wc -c spi-first.bin spi-second.bin
cmp spi-first.bin spi-second.bin && echo "Backups match"
```

Each file must be **33554432** bytes and you must see `Backups match`. Save a copy off the board. Disconnect the programmer before powering the Omega normally.

</details>

In **Terminal 2**, verify the bootloader you extracted during the trial.

```sh
cd ~/Downloads/OmegaPI/uboot
shasum -a 256 -c SHA256SUMS
wc -c OmegaPI-uboot.bin
```

Every file must say `OK`. The file must be **196608** bytes (192 KiB) including padding. Never upload `sd-read.bin`, a ZIP or a card image.

### 2. Connect Ethernet

With the Omega off, insert the Debian card and keep UART connected. Connect an Ethernet cable directly to your computer. Use the Ethernet Expansion on an Omega2+ dock or the Ethernet port on the Omega2S Development Kit.

On a Mac, go to **System Settings → Network → Ethernet → Details → TCP/IP**. Note your current settings, then set **Configure IPv4** to **Manually**.

| Field | Enter on your computer |
| --- | --- |
| IP address | `192.168.8.100` |
| Subnet mask | `255.255.255.0` |
| Router | Leave blank |

Click **OK**. The Omega will use `192.168.8.8`.

### 3. Start Web Recovery

Keep Screen open in Terminal 1. **Leave the UART helper stopped** so you can choose the menu option.

1. Hold **SW_RST** (labelled **WPS_RST** on the Omega2S Development Kit) and turn the Omega on.
2. Release the button as soon as this menu appears.

```text
[ Enter ]: Boot Omega2.
[ 0 ]: Start Web recovery mode.
[ 1 ]: Start command line mode.
[ 2 ]: Flash firmware from USB storage.
```

Press **0** in Terminal 1 during the countdown (40 seconds on our board). Wait for these lines.

```text
HTTP server starting at 192.168.8.8 ...
HTTP server is up and running.
```

### 4. Click uBoot Update

Open **`http://192.168.8.8/`** in your browser. If the console printed a different address, use that address.

On the **Firmware Update** page, leave the form empty. Click **uBoot Update** at the bottom, circled below. Avoid **ART Update**.

<img src="https://raw.githubusercontent.com/ELGLabs/OmegaPI/main/docs/images/web-recovery.png" width="490" alt="Firmware Update page with the uBoot Update link highlighted below the warning box">

### 5. Flash U-Boot

Check that the heading now says **uBoot Update**. If you cannot see this page, stop.

Click **Choose File** and select **Downloads → OmegaPI → uboot → OmegaPI-uboot.bin**. Confirm the filename beside the button.

<img src="https://raw.githubusercontent.com/ELGLabs/OmegaPI/main/docs/images/uboot-update.png" width="490" alt="uBoot Update page showing OmegaPI-uboot.bin selected and the green Update! button">

Click **Update!** once. **Keep power connected.** Even after the browser confirms the upload, the Omega is still writing. Watch for `U-BOOT UPGRADING` in Terminal 1. Leave Reset released and let the board restart by itself.

After the automatic restart, restore your computer's Ethernet settings and [log in to Debian](#first-boot).

Based on [Onion’s Web Recovery guide](https://docs.onion.io/omega2-docs/Web-Recovery-flash-bootloader.html). Screenshots show [Onion’s recovery pages](https://github.com/ELGLabs/omega2-bootloader/tree/0ee7d63797a7425095e9e56672ea9ce8f3a7fb8e/httpd/vendors/onion) rendered locally with the OmegaPI filename.

## Troubleshooting

- **No Wi-Fi or SSH?** Log in over UART. Run `omega wifi status` and `cat /run/omega-wifi.log`. Look for `AP-ENABLED` and `SSH ready`. Connect to the Omega’s own network. Ethernet and home Wi-Fi cannot reach this SSH listener.
- **No serial output?** Open Screen before power-on. Check the port, baud rate, common ground and crossed TX/RX wires.
- **OpenWrt started?** Stock U-Boot needs the UART helper. With OmegaPI U-Boot, `using stock SPI` means it could not load Debian from the card. Check the card and [compare release versions](https://github.com/ELGLabs/OmegaPI/blob/main/docs/boot.md#check-the-bootloader-pairing).
- **Can't open Web Recovery?** Check for `HTTP server is up and running.` on UART. Check the Ethernet cable and enter `http://192.168.8.8/` in the address bar. The IP ending in `.100` belongs to your computer.
- **Want OpenWrt back?** Shut down Debian with `sync && /usr/sbin/shutdown -h -H now`. Wait for `System halted`, power off and put the original card back. Hold Reset at power-on, release at the menu and press **Enter** to boot OpenWrt once.
- **No menu after flashing?** Check power and UART first. If the bootloader is damaged, restore your own backup with the external programmer.
