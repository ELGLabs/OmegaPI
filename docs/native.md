# From OnionOS to native Debian

**Already running OmegaPI on a Persistent card?** [Update the apps](update.md) to try the development branch. Keep the working card and U-Boot together. For a new board, begin with [installation](install.md). The [original Omega2 guide](https://docs.onion.io/omega2-docs/index.html) and the [0.3.4 cross-reference](onion-0.3.4.md) cover individual tasks.

## Check your board first

The supported target has **128 MiB RAM, 32 MiB SPI NOR and microSD**. Omega2+ has a card slot. Omega2S+ needs the slot wired on its carrier and a suitable antenna. The 64 MiB Omega2 and Omega2S have a different memory layout. Do not install this U-Boot on those boards. The [Dock selector](docks.md) changes the pin map only.

U-Boot loads Linux. The early boot program checks the card, mounts the selected root and starts Debian as PID 1. Run these commands on the Omega to see which system is running.

```sh
cat /etc/debian_version
dpkg --print-architecture
readlink /proc/1/exe
cat /run/omega-origin
```

Look for Debian 12, `mipsel` and `/usr/sbin/init`. **Debian ext4 persistent root** keeps your files after shutdown. **tmpfs upper** loses changes when power goes off. A line about a RAM trial early in the boot log can appear before the final selection.

## What changes when you update

| Choose | What it changes | What stays in place |
| --- | --- | --- |
| [Console update](console.md#use-the-mac-updater) | Web apps, supported commands, helper programs and required application dependencies | Kernel, boot files, account, network profiles, files and AVR sketch |
| [Full image on a spare card](install.md#prepare-the-card) | Debian, startup services, kernel and recovery root. Development images add 32 MiB of compressed RAM swap when available. | SPI flash and Arduino firmware. Automatic boot still requires a [matching monitor](boot.md#check-the-bootloader-pairing). |
| [Temporary UART boot](install.md#try-debian-over-uart) | Starts a matched build for this boot | Original U-Boot. Choose the RAM card if changes must disappear on reboot. |

A console update uses the drivers and system services already on your card. It cannot add a missing pin mux, MQTT broker, clock daemon or zram device. On the development branch, `onion doctor` summarizes local services, memory, storage and radio status without listing network names. Keep a copy of the update folder for [rollback](console.md#undo-a-development-console-update).

## Porting a script

These links identify the upstream code used to compare behavior. The firmware baseline is [0.3.4 build 259](https://github.com/OnionIoT/source/blob/8c8c87ef8f1c584543ae69396a958e9c365b5d90/.config.O2). The companion repositories have their own revision histories.

| Onion reference | Try on Debian | Details that matter |
| --- | --- | --- |
| [Onion Console](https://github.com/OnionIoT/Onion-Console/tree/be676e2458a7e3964a5a6d79468df854ab49fda1) · [setup wizard](https://github.com/OnionIoT/setup-wizard/tree/d1544ecfbba782db47615cbc4a1ed3e858613015) | [Setup, Terminal and Files](console.md#development-build-checks) | Change the public password through SSH or UART first. The web Terminal uses a separate Debian login. |
| [wifisetup](https://github.com/OnionIoT/wifisetup/tree/d17bb4f6bc971207dad538226953e1b17ea51531) · [wifi-manager](https://github.com/OnionIoT/wifi-manager/tree/da69b21b5bd76a7a7ee6aa32449db2bc2f98e069) | `wifisetup list`, `iwinfo apcli0 info` | The access point is `ap0` and the station is `wlan0`. They share a channel. Leave BSSID blank for roaming. Applying changes interrupts the connection. |
| [Onion network calls](https://github.com/OnionIoT/onion-ubus/tree/3ee5b5af0131b1d97f94c3e169667e4ef5d90ced) · [router](https://github.com/OnionIoT/omega-as-router/tree/afbf91fdcfe3bace65990a5fd60a51d083c3ad0d) | `ubus list`, `ubus call network.interface.wwan status` | [Selected local calls](onion-0.3.4.md#compatibility-commands) use Debian tools. Sharing uses IPv4 routing and NAT. There is no network RPC daemon. |
| [Onion Scripts](https://github.com/OnionIoT/Onion-Scripts/tree/924e9240fa9aa873bf2e10cd2e679c2d42c25955) · [installer](https://github.com/OnionIoT/console-install-tool/tree/41e8d7c4256367490e48c3e0c97a90ea99a31eac) | `onion time status`, `console-install-tool --check` | The installer checks bundled assets offline. Install Debian packages with `apt`. OpenWrt IPKs, procd scripts and firmware upgrade files require porting. |
| [Pin mux](https://github.com/OnionIoT/omega2-ctrl/tree/e7152ba869b1af10e3c4d22938100962eb1d9b0e) · [fast-gpio](https://github.com/OnionIoT/fast-gpio/tree/2da7fb642e25d5af24cea293e109da551cb57895) · [gpioIrq](https://github.com/OnionIoT/gpioIrq/tree/f1a903f6481f2d21d0b2a64d649f1e7fc6f918a3) | `omega dock info`, `omega2-ctrl gpiomux get` | Select the actual Dock before using a header. [Edge monitoring](peripherals.md#watch-a-button-or-sensor-on-the-development-branch) uses libgpiod. An active reader owns the line. |
| [Arduino Dock](https://github.com/OnionIoT/arduino-dock/tree/a62358da3e0e7611b51dc8b041a4428de5f1720d) · [Power Dock](https://github.com/OnionIoT/power-dock/tree/01c7c611ca2ec61ea5b9e33312cdc58a60fd0dba) | `omega dock list`, `omega dock get` | [Arduino Dock 2](docks.md#arduino-dock-2) reserves reset and ISP lines. Reading the AVR signature interrupts its sketch. Original and second-generation Power Docks have different battery circuits. |
| [Expansion drivers](https://github.com/OnionIoT/i2c-exp-driver/tree/0379a6ee3c7fe8ce54e8bf161e8ec7a448fc3572) · [GPS](https://github.com/OnionIoT/ogps/tree/9f93b8269519d81f5f874574b5329909cac0315c) | `ubus -v list i2c_exp`, `omega-serial --help` | [Check addresses and ports](expansions.md) before probing. GPS reads a sample on request. Other serial readers must release the port first. |

## What still needs a bench test

[Download the offline board checklist](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/board-check.html). Open the file in a browser, choose your installation type and record the checks you perform yourself. Save the text report before leaving. It contains no passwords, logs, network names or board identifiers.

[Automated tests](build.md#build-graph) use MIPS guests, virtual radios, simulated GPIO and an AVR model. They can detect a broken command, a lost login or a change that fails to persist. Only a physical setup can establish RF range, voltage, timing and compatibility with the actual peripheral. Check the [board results](board-results.md) for the exact hardware and software combinations tested.
