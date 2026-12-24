# Omega2 hardware on Debian 12

This profile targets the MT7688, 128 MiB RAM and an **Onion Arduino Dock 2 with an ATmega328P**. The tools use the Linux GPIO, SPI, I²C, PWM, LED, input, serial, Ethernet and wireless drivers. They require a root console. No network credentials are built into the image.

## First checks

```sh
omega-selftest
omega status
omega gpio list
ip -br link
iw dev
i2cdetect -l
lsusb -t
```

`omega-selftest` checks userspace without probing an external bus. `omega status --require-all` also checks device nodes. A device node alone cannot confirm electrical connectivity to an external device.

| Interface | Linux endpoint | Pin use |
| --- | --- | --- |
| General I/O | `/dev/gpiochip0` and bank 1 | The CLI accepts free GPIO 0–3, 14, 35–37. Availability on headers depends on the carrier. |
| System LED | `/sys/class/leds/amber:system` | GPIO44, active low |
| SW_RST | `/dev/input/event*` | GPIO38, active high. Reports KEY_RESTART. No factory reset handler in Debian. |
| PWM0 | `/sys/class/pwm/pwmchip*/pwm0` | GPIO18. Other channels conflict with the Arduino reset and UART2. |
| UART0 | `/dev/ttyS0` | Console, GPIO12/13 at 115200 8N1 |
| UART1 | `/dev/ttyS1` | Arduino Dock, GPIO45/46 |
| UART2 | `/dev/ttyS2` | GPIO20/21 |
| I²C | `/dev/i2c-0` | GPIO4/5 at 100 kHz. Shared with the Dock. |
| SPI | `/dev/spidev0.1` | CS1 on GPIO6, clock and data on 7–9. Half duplex. CS0 belongs to NOR. |
| Dock ISP | `avrdude` with `omegadock` | SCK 15, MOSI 16, MISO 17, inverted reset 19 |
| Wi-Fi | `wlan0` and optional `ap0` | MT7628 WMAC with mt76 and per-board calibration |
| Ethernet | `lan0` and CPU link `eth0` | Only port 0. EPHY1–4 share the SD pads. |
| Storage | `/dev/mmcblk0p1` | Read-only Debian carrier. The kernel uses the SDXC pin group. |
| USB host | EHCI/OHCI | Mass storage, USB serial, HID, UVC and USB audio drivers are built in. |

Observe the [Onion special pin requirements](https://documentation.onioniot.com/omega2-docs/hardware-interfaces/special-pins/). The Omega pins use 3.3 V logic. Do not wire 5 V Arduino outputs directly to the module. Preserve GPIO11 and the boot strap levels. Do not assign the shared flash pins or SW_RST as free outputs. No flash MTD device is registered. The read-only SPI driver caches just the first KiB of the factory partition for calibration and MAC cells.

## GPIO, LED and PWM

Only use outputs on a known, unloaded pin or a compatible circuit. The LED command uses Linux triggers.

```sh
omega led heartbeat
omega led on
omega gpio get 0
omega gpio set 0 1
omega gpio get 0
omega gpio set 0 0
omega gpio release 0
omega pwm set 1000 25
omega pwm off
```

`set` holds the value after the command exits. `release` returns a pin owned by the CLI to input. Raw `gpiod` tools support line inspection and edge events. Global GPIO numbers are fixed on this board to keep Bookworm AVRDUDE's legacy interface usable. Other GPIO users should prefer the character device. Use `python3` with `gpiod`, `smbus`, `spidev` or `serial` for applications.

The image has a fixed pin map. It does not expose arbitrary memory writes. For a different combination of shared functions, adjust [the board device tree](../src/omega-sd.dtsi) and rebuild. GPIO19 is kept out of the PWM group for the Dock.

## Arduino Dock 2

The [Dock wiring](https://documentation.onioniot.com/omega2-legacy/Hardware-Overview/Docks/Arduino-Dock-2/) allows serial operation and ISP. Select the sketch's actual baud rate. Exit picocom with Ctrl-A then Ctrl-X. The serial terminal does not require programming the AVR.

```sh
omega arduino serial 115200
omega arduino signature
omega arduino backup /tmp/flash.hex
omega arduino verify /tmp/flash.hex
```

An ISP session resets the microcontroller temporarily. Signature, backup and verify use AVRDUDE's no-write mode. A healthy ATmega328P returns `0x1e950f`. The separate `omega arduino reset` command pulses GPIO19. The flash backup captures program memory only. Copy it off the RAM overlay before powering down.

For intentional ISP programming, see `omega arduino flash --help`. A write requires an explicit erase flag and a valid Intel HEX file. Flash and any Arduino bootloader can be erased, and EEPROM can be lost depending on fuses. This tool does not write fuse or lock settings. Ordinary boot and self-test leave the sketch alone.

## Wi-Fi and Ethernet

```sh
omega wifi status
omega wifi connect "My WiFi"
omega wifi ap "OmegaPI lab" --channel 6
omega wifi ap-stop
omega wifi disconnect
```

Both Wi-Fi commands ask for a WPA2 passphrase on a hidden prompt. Use `--password-stdin` with a protected pipe for noninteractive use. The helper accepts ASCII network names with letters, digits, underscores, dots, spaces and hyphens. It keeps runtime configurations in `/run/omegapi` with restricted permissions. Do not put passwords on command lines or in a public build.

The station requests IPv4 using DHCP unless given `--no-dhcp`. The access point uses WPA2-PSK/CCMP, isolates stations and runs DHCP on `ap0` at `192.168.77.1/24`. It is local only, with no automatic forwarding or Internet sharing. Pick a nonoverlapping subnet for the upstream network. To use both roles, associate the station first. The AP follows its channel when possible. The radio supports only one active channel. Check local radio rules and `iw reg get` before transmitting. Never override the region to gain access to prohibited channels.

For an Ethernet expansion, attach the RJ45 adapter and cable first. The CPU-facing interface carries switch traffic. Put the IP address on the external port.

```sh
ip link set eth0 up
ip link set lan0 up
ethtool lan0
dhclient -4 -1 lan0
```

The default overlay is volatile. Even on a [writable root](persistent-root.md), the Wi-Fi helper keeps its configuration in RAM. Use a correct date before relying on TLS. The Debian image does not import the OpenWrt network configuration or credentials. Network services start only when requested.

## Validation scope

The build checks the hardware configuration, embedded device tree, RAM address ranges, firmware, matching root and kernel, SD path and transfer checksums. QEMU runs the Debian guest with 128 MiB and checks the target commands and language bindings. The Malta machine does not emulate the MT7688 Wi-Fi, Ethernet switch, pin controller or Dock. UART, bus and network data transfers to external devices require physical peers.
