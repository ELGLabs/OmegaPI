# From Onion firmware 0.3.4 to OmegaPI

Start with the [installation guide](install.md), [web console](console.md) or [hardware commands](peripherals.md). This page translates the 125 entries in the [original Omega2 guide](https://docs.onion.io/omega2-docs/index.html) to [OmegaPI v0.6.0](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.6.0). The [v0.4.2 manual](https://github.com/ELGLabs/OmegaPI/blob/v0.4.2/docs/console.md) covers the earlier release.

The original test board reported [Onion 0.3.4 build 259](https://github.com/OnionIoT/source/blob/8c8c87ef8f1c584543ae69396a958e9c365b5d90/build_info.json). The [v0.3.4 tag](https://github.com/OnionIoT/source/blob/v0.3.4/build_info.json) points to build 257. The [changes through build 259](https://github.com/OnionIoT/source/compare/v0.3.4...8c8c87ef8f1c584543ae69396a958e9c365b5d90) adjust the Pro flash layout and build metadata. Both have the same [.config.O2 profile](https://github.com/OnionIoT/source/blob/8c8c87ef8f1c584543ae69396a958e9c365b5d90/.config.O2). It distinguishes bundled packages (`=y`) from options available to build (`=m`). The [changelog](https://github.com/OnionIoT/source/blob/v0.3.4/CHANGELOG.md) records the move to OnionOS in 0.2.1. Several pages in the same guide describe the older Console. OmegaPI combines the useful parts of both desktops on **Debian 12 mipsel and Linux 7.4**.

This is a guide to equivalent tasks. GPIO numbers, devices wired to a bus, memory limits, init scripts, Wi-Fi drivers and package formats matter. Read [the board results](board-results.md) separately from the [emulator and browser tests](build.md#build-graph). A driver or a button alone cannot establish electrical compatibility.

For the development branch, see [what runs on Debian](native.md). It separates application updates, full images and hardware that still needs testing.

## Start here

| Onion guide | On OmegaPI |
| --- | --- |
| [Getting started](https://docs.onion.io/omega2-docs/get-started.html) · [First setup](https://docs.onion.io/omega2-docs/first-time-setup.html) | [Prepare the card](install.md#prepare-the-card), join the board’s Wi-Fi and change both public passwords. Open **Setup** to configure the router and check the software version. |
| [Setup from a shell](https://docs.onion.io/omega2-docs/first-time-setup-command-line.html) · [Troubleshooting](https://docs.onion.io/omega2-docs/first-time-troubleshooting.html) | Use UART0 at 115200 8N1 or SSH. At the first login, enter the current password again before choosing a new one. Check the antenna with power off if only nearby networks work. |
| [Console](https://docs.onion.io/omega2-docs/using-the-console.html) · [Command line](https://docs.onion.io/omega2-docs/using-the-command-line.html) | [Sign in](console.md#sign-in) with the new Debian password. Terminal uses a separate Debian login. |
| [Device name](https://docs.onion.io/omega2-docs/omega-name.html) | The AP uses `Omega-XXXX` from the last four hex digits of the radio MAC. On the new image, try `http://omega-xxxx.local/` on a client with mDNS support. HTTP redirects to the AP’s HTTPS address. |
| [No Dock](https://docs.onion.io/omega2-docs/hardware-prep-no-dock.html) | Follow the pinout and power instructions for your actual module. Omega2S+ needs a carrier, an external antenna and a wired SD slot. A USB serial adapter alone does not supply these. |
| [IP collision](https://docs.onion.io/omega2-docs/fix-ip-addr-collisions.html) | If your router uses 192.168.3.0/24, change **Access point IP** to an unused subnet such as 192.168.9.1. See [changing the IP](console.md#change-the-access-point-address). |

## Modules, carriers and add-ons

| Onion guide | Fit and limits |
| --- | --- |
| [Hardware overview](https://docs.onion.io/omega2-docs/hardware-overview.html) · [Dock compatibility](https://docs.onion.io/omega2-docs/dock-compatibility.html) | Check connector orientation, voltage and shared pads before powering up. The software profile reserves the Arduino Dock 2 ISP and reset lines. |
| [Omega2](https://docs.onion.io/omega2-docs/omega2.html) · [Omega2+](https://docs.onion.io/omega2-docs/omega2p.html) · [Omega2S and 2S+](https://docs.onion.io/omega2-docs/omega2s.html) | Targets the **128 MiB RAM / 32 MiB flash** variants with microSD. The 64 MiB variants and the eMMC development kit need separate builds. |
| [Pro](https://docs.onion.io/omega2-docs/omega2-pro.html) · [Dash](https://docs.onion.io/omega2-docs/omega2-dash.html) · [LTE](https://docs.onion.io/omega2-docs/omega2-lte.html) | These products have different onboard hardware. Their battery circuits, screens and cellular modems have no dedicated OmegaPI image. |
| [Expansion Dock](https://docs.onion.io/omega2-docs/expansion-dock.html) · [Mini Dock](https://docs.onion.io/omega2-docs/mini-dock.html) · [Breadboard Dock](https://docs.onion.io/omega2-docs/breadboard-dock.html) | UART0, USB and header access depend on the carrier. Select [the Dock profile](docks.md) explicitly. On Expansion Dock, `expled 0xf21133` controls the active-low RGB LED. |
| [Power Dock](https://docs.onion.io/omega2-docs/power-dock.html) · [Power Dock 2](https://docs.onion.io/omega2-docs/power-dock-2.html) | `power-dock2 -j` reads the second model’s battery ADC. Use [the matching Dock profile](docks.md#power-dock) to enable indicator pulses. `power-dock -l` reads the original four-level indicator. |
| [Arduino Dock 2](https://docs.onion.io/omega2-docs/arduino-dock-2.html) | [UART1, signature, reset and ISP](peripherals.md#arduino-dock-2) target the ATmega328P. Opening the app leaves the running sketch alone. [The optional sketch](docks.md#arduino-dock-2) enables direct digital, analog and PWM controls. |
| [Relay](https://docs.onion.io/omega2-docs/relay-expansion.html) · [PWM](https://docs.onion.io/omega2-docs/pwm-expansion.html) · [OLED](https://docs.onion.io/omega2-docs/oled-expansion.html) · [ADC](https://docs.onion.io/omega2-docs/adc-expansion.html) | Use [the matching expansion tools](expansions.md). Check addresses, supplies and loads before sending commands. |
| [Ethernet](https://docs.onion.io/omega2-docs/ethernet-expansion.html) · [GPS](https://docs.onion.io/omega2-docs/gps-expansion.html) | Use `lan0` for wired networking and `/dev/ttyACM0` for the USB GPS receiver. |
| [NFC/RFID](https://docs.onion.io/omega2-docs/nfc-rfid-expansion.html) · [Proto](https://docs.onion.io/omega2-docs/proto-expansion.html) | The PN532 shares UART1 with the Dock. No automatic probing. The Proto board is passive and follows the header pin assignments. |

## Everyday operations

| Onion guide | On OmegaPI |
| --- | --- |
| [Using the Omega](https://docs.onion.io/omega2-docs/doing-stuff.html) · [GPIOs](https://docs.onion.io/omega2-docs/using-gpios.html) | `omega gpio list`, `gpioctl get 14` and `fast-gpio read 14` use Linux GPIO. Read [the pin table](peripherals.md#first-checks) before changing direction. |
| [The amber LED](https://docs.onion.io/omega2-docs/the-omega-led.html) | `omega led heartbeat`, `omega led timer --on-ms 500 --off-ms 120` or `omega led morse SOS`. The Linux LED is `amber:system`. Morse runs once in userspace. |
| [USB storage](https://docs.onion.io/omega2-docs/usb-storage.html) · [microSD](https://docs.onion.io/omega2-docs/using-a-microsd-card.html) | The full image mounts [USB data partitions](peripherals.md#usb-data-drives) read-only under `/mnt`. Inspect `omega-usb list` and `findmnt /`. The boot card can contain the running Debian root. Shut down before removing it. No auto-execution from removable storage. |
| [Install the Console](https://docs.onion.io/omega2-docs/using-the-omega-installing-the-console.html) · [Transfer files](https://docs.onion.io/omega2-docs/transferring-files.html) | The image includes the Console. Use Files & Editor for the workspace, or `sftp root@192.168.3.1` for larger transfers. |
| [Cloud platforms](https://docs.onion.io/omega2-docs/connecting-to-cloud-platforms.html) | Test MQTT locally before configuring a provider. Supply your own endpoint and credentials separately. The old Onion Cloud is retired. |
| [Reboot](https://docs.onion.io/omega2-docs/rebooting.html) · [Factory reset](https://docs.onion.io/omega2-docs/factory-reset.html) | Use `reboot` or the confirmed restart in Settings. SW_RST remains available to U-Boot. There is no unattended long-press erase. For a fresh installation, boot a matching spare card. |
| [Upgrade](https://docs.onion.io/omega2-docs/using-the-omega-updating.html) | `oupgrade -v` reports OmegaPI and Debian. `oupgrade -c` compares the installed application version with a public OmegaPI release. No OpenWrt firmware is written. |
| [USB audio](https://docs.onion.io/omega2-docs/usb-playing-audio.html) | Use `aplay -l`, `arecord -l` and `alsamixer` with a USB Audio Class device. Select its ALSA card number explicitly. |
| [Arduino programming over Wi-Fi](https://docs.onion.io/omega2-docs/flash-arduino-dock-wirelessly.html) | Transfer Intel HEX by SFTP, back up program memory and use [the explicit ISP procedure](peripherals.md#arduino-dock-2). This can replace the AVR bootloader. There is no Arduino IDE network-port service or automatic programming. |
| [Pin mux](https://docs.onion.io/omega2-docs/pin-multiplexing.html) · [PWM](https://docs.onion.io/omega2-docs/generating-pwm-signals.html) | `omega2-ctrl gpiomux get` reports the supported groups. [Switch functions](peripherals.md#switch-expansion-functions) before using hardware channels 0–3. Use [software PWM](peripherals.md#software-pwm) on a free general GPIO. GPIO19 resets the ATmega on Arduino Dock 2. See [all groups](docks.md#change-a-group-of-pins). |
| [I²C](https://docs.onion.io/omega2-docs/communicating-with-i2c-devices.html) · [SPI](https://docs.onion.io/omega2-docs/communicating-with-spi-devices.html) | Bus 0 is exposed at `/dev/i2c-0`. Use `/dev/spidev0.1` for external SPI. The flash chip select is reserved. |
| [UART](https://docs.onion.io/omega2-docs/uart1.html) · [1-Wire](https://docs.onion.io/omega2-docs/communicating-with-1w-devices.html) | UART0 is the login console, UART1 serves the Dock and UART2 shares pins with PWM. [Set up 1-Wire](expansions.md#set-up-a-1-wire-bus) using a free GPIO or a DS2490. Keep GPIO19 for the Arduino Dock. |

## Packages and automation

| Onion guide | Debian workflow |
| --- | --- |
| [Software](https://docs.onion.io/omega2-docs/omega-and-software.html) · [OPKG](https://docs.onion.io/omega2-docs/using-opkg.html) | On a Persistent card, use `apt update`, `apt search NAME` and `apt install NAME`. Install Bookworm mipsel or architecture-independent packages. OpenWrt IPKs and software feeds are incompatible. |
| [Git](https://docs.onion.io/omega2-docs/installing-and-using-git.html) · [Python](https://docs.onion.io/omega2-docs/installing-and-using-python.html) | Python 3 is bundled. Install `git` and `python3-venv` as needed. Use a virtual environment for pip-installed libraries. |
| [Node.js](https://docs.onion.io/omega2-docs/installing-and-using-nodejs.html) · [PHP](https://docs.onion.io/omega2-docs/installing-and-using-php.html) · [Node-RED](https://docs.onion.io/omega2-docs/node-red-article.html) | Check `apt-cache policy nodejs npm php-cli` on the device. Runtime and native module availability depend on mipsel. Node-RED is an optional Pro workflow and is outside this image. |
| [Automation](https://docs.onion.io/omega2-docs/automation.html) · [At boot](https://docs.onion.io/omega2-docs/running-a-command-on-boot.html) · [Scheduling](https://docs.onion.io/omega2-docs/running-a-command-on-a-schedule.html) | Use `crontab -e` with `@reboot` or a five-field schedule. Specify full executable paths. Jobs can run before Wi-Fi is ready. Check `/run/omega-wifi-start` before relying on the AP. |

## Network roles

| Onion guide | On OmegaPI |
| --- | --- |
| [Connectivity](https://docs.onion.io/omega2-docs/omega-and-connectivity.html) · [Wireless](https://docs.onion.io/omega2-docs/the-omega-and-wireless-connectivity.html) | The integrated radio runs an AP and a station on the same channel. Use [Wi-Fi](console.md#share-your-routers-internet-connection) or `wifisetup`. Persistent saves up to 12 networks. |
| [IP addresses](https://docs.onion.io/omega2-docs/finding-omega-ip-address.html) | Run `ubus call network.interface.wwan status` for the router side or `ubus call network.interface.wlan status` for the AP. The Linux names are `wlan0` and `ap0`. Management listeners stay on the AP. |
| [Ethernet port](https://docs.onion.io/omega2-docs/the-ethernet-port.html) · [Using Ethernet](https://docs.onion.io/omega2-docs/using-ethernet-expansion.html) · [Expansion link](https://docs.onion.io/omega2-docs/using-the-ethernet-expansion-dummy.html) | Run `onion ethernet check`. Choose an [Ethernet mode](peripherals.md#ethernet-modes) to request DHCP or provide it to a directly connected client. Persistent cards save the choice unless you pass `-t`. The first boot leaves the port unconfigured. |
| [Network devices](https://docs.onion.io/omega2-docs/omega-as-a-network-device.html) · [Router](https://docs.onion.io/omega2-docs/omega-router.html) | Start an AP without a station, connect Ethernet to the router, then run `onion ethernet router`. Rejoin the AP to renew the gateway and DNS lease. |
| [Wi-Fi range extender](https://docs.onion.io/omega2-docs/wifi-range-extender.html) | A station with a usable default route and a separate AP subnet enables IPv4 address translation. The phone keeps using the Omega’s own SSID. |
| [Ethernet bridge](https://docs.onion.io/omega2-docs/ethernet-bridge.html) | `onion ethernet bridge` routes the Ethernet client through the Wi-Fi station. This is IPv4 NAT with a separate DHCP range. Layer 2 broadcast domains remain separate. |

## Expansion applications

| Onion guide | Commands and apps |
| --- | --- |
| [Using hardware](https://docs.onion.io/omega2-docs/using-omega-hardware.html) · [Relay](https://docs.onion.io/omega2-docs/using-relay-expansion.html) | Check the [address switches](expansions.md) and choose **Relay Control** or `relay-exp read all`. |
| [PWM](https://docs.onion.io/omega2-docs/using-pwm-expansion.html) · [OLED](https://docs.onion.io/omega2-docs/using-oled-expansion.html) | **PWM Expansion** addresses 16 external channels. **OLED Control** provides text, display and scrolling controls. Use `oled-exp` for framebuffer data. |
| [GPS](https://docs.onion.io/omega2-docs/using-gps-expansion.html) | `ubus call gps info` and `omega-serial gps` read a bounded NMEA sample on demand. A device without a fix can return `{"signal":false}`. |
| [RFID/NFC](https://docs.onion.io/omega2-docs/using-rfid-nfc-expansion.html) | The full image includes Debian libnfc utilities. No PN532 application or UART1 auto-detection is enabled on the Arduino Dock profile. |
| [ADC](https://docs.onion.io/omega2-docs/using-adc-expansion.html) | **Sensor Monitor** plots a moving 10, 20 or 30 sample window. Use `adc-exp -j all` for one four-input sample. Also see [Qwiic and camera](expansions.md#additional-apps) for selected optional OnionOS apps. |

## Storage, building and recovery

| Onion guide | On OmegaPI |
| --- | --- |
| [Advanced topics](https://docs.onion.io/omega2-docs/advanced-topics.html) · [Extra memory](https://docs.onion.io/omega2-docs/extending-omega-memory.html) | Inspect `free -h` and `swapon --show`. No swap file is created automatically on the boot card. Frequent swapping adds flash wear. |
| [Manual firmware installation](https://docs.onion.io/omega2-docs/manual-firmware-installation.html) · [External root](https://docs.onion.io/omega2-docs/boot-from-external-storage.html) | [Choose a matched SD image](install.md) or [a separate persistent root](persistent-root.md). Debian uses a kernel-matched SquashFS and a checked ext4 root selector. An OpenWrt overlay is a different format. |
| [MAC addresses](https://docs.onion.io/omega2-docs/mac-address.html) | Read `/sys/class/net/wlan0/address`, `/sys/class/net/ap0/address` and `/sys/class/net/lan0/address` for the live interfaces. The virtual AP may use a locally administered address. No fixed vendor prefix is assumed. |
| [Native C](https://docs.onion.io/omega2-docs/c-compiler-on-omega.html) · [Cross-compilation](https://docs.onion.io/omega2-docs/cross-compiling.html) | For small programs, install `build-essential` on a Persistent card. For larger projects use [the cross-build environment](build.md) and `mipsel-linux-gnu-gcc`. |
| [Bootloader](https://docs.onion.io/omega2-docs/the-bootloader.html) · [Web Recovery](https://docs.onion.io/omega2-docs/Firmware-Flashing-Web-Recovery.html) · [USB firmware](https://docs.onion.io/omega2-docs/Firmware-Flashing-from-USB-storage.html) | Firmware recovery paths concern the flash OS. Never upload a Debian card image, root filesystem or kernel to a firmware or ART field. [Try UART first](install.md#try-debian-over-uart). |
| [Bootloader update](https://docs.onion.io/omega2-docs/Web-Recovery-flash-bootloader.html) | Follow the [illustrated U-Boot procedure](install.md#install-u-boot-with-web-recovery) only after checking the board, recovery method and pairing. A console-only update never needs this step. |

## Working in a terminal and browser

| Onion guide | On OmegaPI |
| --- | --- |
| [Command line](https://docs.onion.io/omega2-docs/the-command-line.html) · [Connect](https://docs.onion.io/omega2-docs/connecting-to-the-omega-terminal.html) | `ssh root@192.168.3.1` or UART0. Debian OpenSSH supports keys and SFTP. [First boot](install.md#first-boot) requires a password change. |
| [Join Wi-Fi](https://docs.onion.io/omega2-docs/connecting-to-wifi-networks-command-line.html) · [AP settings](https://docs.onion.io/omega2-docs/adjusting-ap-network-through-command-line.html) | `wifisetup scan`, `wifisetup list`, `wifisetup -ap info`, [edit and reload](console.md#command-line). Credentials stay out of listings. |
| [Upgrade by shell](https://docs.onion.io/omega2-docs/updating-the-omega.html) · [Development](https://docs.onion.io/omega2-docs/developing-using-the-command-line.html) | Run `onion os version` or `onion os check`. Create scripts with `nano`, test with `sh` or `python3`, and use the [LED examples](peripherals.md#gpio-led-and-pwm). |
| [Console series](https://docs.onion.io/omega2-docs/the-console.html) · [Install](https://docs.onion.io/omega2-docs/console-series-installing-the-console.html) · [Access](https://docs.onion.io/omega2-docs/accessing-the-console.html) | Open **https://192.168.3.1/OnionOS/**. Check `omega-web fingerprint` in a trusted terminal before accepting the device certificate. No Internet connection is required. |
| [Router setup](https://docs.onion.io/omega2-docs/connecting-to-wifi-using-console.html) · [AP settings](https://docs.onion.io/omega2-docs/adjusting-omega-ap-network-using-console.html) | Wi-Fi shows signal, saved network priority and sharing state. Save changes first. **Apply changes** disconnects the browser and SSH during the restart. |
| [Console updates](https://docs.onion.io/omega2-docs/updating-the-omega-using-console.html) · [Add apps](https://docs.onion.io/omega2-docs/installing-apps.html) | Settings checks public OmegaPI releases on request. **Manage apps** enables or removes bundled tools from the launcher offline. It cannot download arbitrary packages. |
| [Development in Console](https://docs.onion.io/omega2-docs/developing-using-the-console.html) | Create files in **Files & Editor**, then open **Terminal** and `cd /root/OmegaPI`. Drafts live in that browser tab until saved. |

## Linux and configuration

| Onion guide | Debian workflow |
| --- | --- |
| [Linux introduction](https://docs.onion.io/omega2-docs/linux-introduction.html) · [Beginners](https://docs.onion.io/omega2-docs/linux-for-omega-beginners.html) · [CLI](https://docs.onion.io/omega2-docs/the-command-line-interface.html) | Run `uname -a`, `cat /etc/os-release`, `dpkg --print-architecture` and `cat /run/omega-origin` to identify the installed system and root mode. |
| [Files](https://docs.onion.io/omega2-docs/exploring-the-file-system.html) · [Redirection](https://docs.onion.io/omega2-docs/redirection.html) · [Shell scripting](https://docs.onion.io/omega2-docs/shell-scripting.html) · [Permissions](https://docs.onion.io/omega2-docs/ownership-and-permissions.html) | Standard Linux tools apply. Debian provides Bash and uses Dash for `/bin/sh`. Use `chmod` and `chown` carefully in a root shell. |
| [UCI](https://docs.onion.io/omega2-docs/intro-to-uci.html) | The [compatibility commands](#compatibility-commands) cover a fixed set of settings. Native Debian tools handle other system administration. |
| [Firmware](https://docs.onion.io/omega2-docs/firmware-reference.html) · [Known issues](https://docs.onion.io/omega2-docs/known-firmware-issues.html) · [Changelog](https://docs.onion.io/omega2-docs/omega-firmware-changelog.html) | Historical issues refer to Onion releases. Check `onion os version` and the matching build’s `packages.tsv` before applying a workaround. No downgrade to the old OpenWrt AVRDUDE packages is needed. |

## Programming interfaces

| Onion guide | On OmegaPI |
| --- | --- |
| [Software reference](https://docs.onion.io/omega2-docs/software-reference.html) · [C I²C](https://docs.onion.io/omega2-docs/i2c-c-library.html) | See [the adapted headers and libraries](../src/expansion/README.md). Link with `-lonioni2c`. Linux combined transactions preserve a repeated start on a register read. |
| [C PWM](https://docs.onion.io/omega2-docs/pwm-expansion-c-library.html) · [C relay](https://docs.onion.io/omega2-docs/relay-expansion-c-library.html) · [C OLED](https://docs.onion.io/omega2-docs/oled-expansion-c-library.html) | Build with the matching headers and link with `-lonionpwmexp`, `-lonionrelayexp` or `-lonionoledexp`. Recompile programs against Debian’s ABI. |
| [Python I²C](https://docs.onion.io/omega2-docs/i2c-python-module.html) · [Python SPI](https://docs.onion.io/omega2-docs/spi-python-module.html) · [Python GPIO](https://docs.onion.io/omega2-docs/gpio-python-module.html) | The [Python 3 examples](peripherals.md#python-3-compatibility) use `OmegaExpansion.onionI2C`, `OmegaExpansion.onionSpi` and `onionGpio`. The SPI adapter supports the Onion half-duplex `xfer3` convention on CS1. |
| [Python PWM](https://docs.onion.io/omega2-docs/pwm-expansion-python-module.html) · [Python relay](https://docs.onion.io/omega2-docs/relay-expansion-python-module.html) · [Python OLED](https://docs.onion.io/omega2-docs/oled-expansion-python-module.html) | Import `pwmExp`, `relayExp` and `oledExp` from `OmegaExpansion`. See [expansion examples](expansions.md). |

## Compatibility commands

The `uci` and `ubus` executables are local adapters. They have no OpenWrt RPC daemon, arbitrary UCI sections, remote method dispatcher or access to flash. Unknown commands fail. Use `wifisetup` for SSIDs and passphrases. Never rely on a saved passphrase appearing in command output.

```sh
uci show wireless
uci get 'system.@led[0].sysfs'
ubus list
ubus call system board
ubus call network.interface.wlan status
ubus call network.interface.wwan status
```

On a **Persistent** card, `uci set` stages a change. Run `uci changes` to inspect it and `uci revert` to discard pending edits. A commit writes the chosen group. Here are two independent examples.

```sh
uci set 'system.@led[0].trigger=heartbeat'
uci commit system
```

To leave the AP active while stopping station reconnections, run these commands from **UART**. The reload disconnects web and SSH. Set the value to `0` and repeat the commit and reload to reconnect.

```sh
uci set wireless.sta.disabled=1
uci commit wireless
wifi reload
```

| Writable field | Values |
| --- | --- |
| `system.@system[0].hostname` | One DNS label, up to 63 characters |
| `system.@system[0].zonename` | An IANA zone from `onion time list` on the development branch |
| `system.ntp.enabled` | `0` or `1` on a full image. Changes both the running client and the SysV startup setting. The bundled service is a client only. |
| `system.@led[0].trigger` | `default-on`, `none`, `heartbeat`, `timer` |
| `network.wlan.ipaddr` | `192.168.N.1`, with N from 0 to 255 |
| `wireless.ap.hidden` or `wireless.@wifi-iface[0].hidden` | `0` or `1` |
| `wireless.radio0.channel` | 1–11 when offline. The router controls the channel when joined. |
| `wireless.sta.disabled` | `0` or `1` for the entire saved station list |
| `wireless.radio0.disabled` | `1` suppresses both AP and station. On the development branch, applying this to a running AP requires `omega wifi reload --allow-ap-stop` from UART. Use UART to set it back to `0`, commit and reload. |

### Local Onion calls on the development branch

Onion Wi-Fi scripts can enumerate saved stations starting at `uci get 'wireless.@wifi-config[0].ssid'`. Each entry exposes the SSID, encryption, disabled flag and optional BSSID. Use `wireless.client` or `wireless.@wifi-iface[1]` for the preferred enabled station. The active connection may differ. Check `wifi status` to see which router is in use. Passphrases and keys are omitted. The radio aliases `wireless.ra0` and `wireless.radio0` refer to the same device.

Use `block info` or `block info /dev/mmcblk0p2` to list partition information. This read-only command uses Debian's `lsblk` and never mounts or formats storage. Use `urlencode 'Omega 2+'` and `urldecode 'Omega%202%2B'` for the [Onion URL helpers](https://github.com/OnionIoT/url-enc-dec/tree/83cae01be739ebe22a30ffdd0e39842ba53301f2). A literal plus stays a plus when decoded.

Run `ubus -v list onion` for the implemented methods. The [original Onion interface](https://github.com/OnionIoT/onion-ubus/tree/3ee5b5af0131b1d97f94c3e169667e4ef5d90ced) uses JSON arguments. These local examples leave pin directions and saved settings unchanged.

```sh
ubus call system info
ubus call network.interface dump
ubus call network.device status '{"name":"ra0"}'
ubus call onion wifi-scan '{"device":"ra0"}'
ubus call onion wifi-setup '{"command":"list"}'
ubus call onion omega-led '{"read_triggers":true}'
ubus call onion gpio '{"command":"status","params":{"gpio":"2"}}'
ubus call onion fast-gpio '{"command":"read","params":{"gpio":2}}'
```

`ra0` refers to the access point (`ap0`), `apcli0` to the router connection (`wlan0`) and `eth0.1` to `lan0`. The scan uses the station interface for both radio names. Signal strength is measured in dBm. `wifi-setup` accepts `list`, `scan`, `info`, `status`, `add`, `edit`, `priority`, `remove`, `enable` and `disable`. Pass a single JSON object over standard input with `ubus call onion wifi-setup -` when the request contains a passphrase. Changes are saved for the next `wifi reload`. Reload from UART because it interrupts network connections.

On a free GPIO, `set-direction` accepts `input` or `output` in `params.value`. Output starts at logical zero. `set` requires output mode. Use `release` when finished. The Dock profile still applies. `rgb-led` accepts `set` with a six-digit `params.colour` on an Expansion Dock. `omega-led` accepts `set_trigger`. An explicit `ubus call onion i2c-scan` probes the bus. Check attached devices before probing. No method runs arbitrary scripts or installs firmware.

### Read the current radio state

The development branch supports the [iwinfo status display](https://github.com/openwrt/iwinfo/blob/fddb86425d7ac61b7366a43236647ab7756768cc/iwinfo_cli.c) and the local [devices and info calls](https://github.com/openwrt/rpcd/blob/469d7852316ef692805396d8af744ec43604b842/iwinfo.c). They use Debian's `iw` to report the active channel and association. Missing fields stay absent when the driver has no measurement.

```sh
iwinfo ra0 info
iwinfo apcli0 info
ubus call iwinfo devices
ubus call iwinfo info '{"device":"apcli0"}'
```

Use `onion doctor` for a report without network names and addresses. The compatibility commands use their own process and do not start an RPC listener.

## Console installation commands

The [older Console guide](https://docs.onion.io/omega2-docs/console-series-installing-the-console.html) uses this sequence. The Debian image already contains the application, so these commands work offline. On a Persistent card, run them to verify the bundled assets and start the console on an active access point.

```sh
uci set onion.console.setup=1
uci set onion.console.install=1
uci commit onion
console-install-tool
```

For the [next-start sequence](https://docs.onion.io/omega2-docs/first-time-setup-command-line.html), set `onion.console.install=2`, commit and leave the request for the next AP start. A successful check and startup clear the request to `0`. Use `console-install-tool --check` to verify the assets alone. Both paths leave your app layout and installed version in place. To replace the files, use [the matching console update](console.md#update-a-persistent-card).

## Network time

On the development branch, the original [`onion time sync` command](https://github.com/OnionIoT/Onion-Scripts/blob/924e9240fa9aa873bf2e10cd2e679c2d42c25955/onion.sh) asks the installed Debian chrony client for fresh samples. It keeps your NTP sources and clock adjustment policy. Run `onion -j time status` again after the router comes online. If the clock remains unsynchronized the command exits nonzero. A missing time client on an older card requires the full image or a separate install.

Use [Settings](console.md#check-the-time) or `onion -j time status` to check the local clock. On a full image, `uci show system.ntp` shows the startup choice and `enable_server=0`. The Debian client uses its packaged time pool and can accept NTP sources from DHCP. It provides no UDP server. To turn synchronization off on a Persistent card, run the commands below. Use `1` to turn it back on.

```sh
uci set system.ntp.enabled=0
uci commit system
```

## Local MQTT

The new **full image** includes a loopback-only Mosquitto broker. For a local test, run the first command in one terminal and the second in another.

```sh
mosquitto_sub -h 127.0.0.1 -t lab/temperature -C 1
mosquitto_pub -h 127.0.0.1 -t lab/temperature -m 23.4
```

The subscriber prints `23.4` and exits. The management AP and the upstream router have no MQTT listener.
