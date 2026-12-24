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
| PWM0 | `/sys/class/pwm/pwmchip*/pwm0` | GPIO18. PWM2 and PWM3 share GPIO20 and 21 with UART2. PWM1 stays off the Dock reset pin. |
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

### Switch expansion functions

`omega mux get` reports the two switchable groups. GPIO18 starts as PWM0. GPIO20 and GPIO21 start as UART2. Stop users of those interfaces before changing their mode. Release exported lines and turn off the PWM channel before switching back. The kernel uses explicitly named pinctrl states and refuses to take GPIO lines held by other applications. Reboot restores the board defaults.

```sh
omega mux get
omega mux set pwm0 gpio
omega gpio input 18
omega gpio get 18
omega gpio release 18
omega mux set pwm0 pwm
omega mux set uart2 pwm23
omega pwm set 1000 25 --channel 2
omega pwm off --channel 2
omega mux set uart2 uart
```

`omega mux set uart2 gpio` releases both UART2 pins for general I/O. For other assignments, adjust [the board device tree](../src/omega-sd.dtsi) and rebuild. UART0, UART1, the Dock reset line, I²C, SPI and SD are excluded from runtime switching. The tools do not use `/dev/mem`.

### Onion command compatibility

These entry points cover common [GPIO commands](https://documentation.onioniot.com/omega2-legacy/Doing-Stuff/Using-GPIOs/) and [pin multiplexing](https://documentation.onioniot.com/omega2-docs/hardware-interfaces/pin-multiplexing/). They call the same Linux interfaces and apply the same pin restrictions as `omega`.

| Command | Supported forms |
| --- | --- |
| `gpioctl` | `dirin`, `dirout`, `dirout-high`, `dirout-low`, `get`, `set`, `clear`, `release` followed by the pin number |
| `fast-gpio` | `set-input PIN`, `set-output PIN`, `get-direction PIN`, `read PIN`, `set PIN 0` or `set PIN 1`, `release PIN` |
| `fast-gpio pwm PIN HZ PERCENT` | Hardware PWM on 18, 20 or 21 after selecting its PWM mode. Stop with `omega pwm off --channel N`. |
| `omega2-ctrl gpiomux` | `get`, `set pwm0 gpio`, `set pwm0 pwm`, `set uart2 uart`, `set uart2 gpio`, `set uart2 pwm23` |
| `arduino-dock` | Same subcommands and write confirmation as `omega arduino` |

`dirout` and `set-output` start low. Use `dirout-high` for an initial high level. The compatibility commands provide shell syntax, without the direct register timing or software PWM of Onion’s original utility.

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

Both Wi-Fi commands ask for a WPA2 passphrase on a hidden prompt. Use `--password-stdin` with a protected pipe for noninteractive use. The helper accepts ASCII network names with letters, digits, underscores, dots, spaces and hyphens. Runtime configuration files have restricted permissions under `/run/omegapi`. Do not put passwords on command lines or in a public build.

The station requests IPv4 using DHCP unless given `--no-dhcp`. The access point uses WPA2-PSK/CCMP, isolates stations and runs DHCP on `ap0` at `192.168.77.1/24`. It is local only, with no automatic forwarding or Internet sharing. Pick a nonoverlapping subnet for the upstream network. To use both roles, associate the station first. The AP follows its channel when possible. The radio supports only one active channel. Check local radio rules and `iw reg get` before transmitting. Never override the region to gain access to prohibited channels.

For an Ethernet expansion, attach the RJ45 adapter and cable first. The CPU-facing interface carries switch traffic. Put the IP address on the external port.

```sh
ip link set eth0 up
ip link set lan0 up
ethtool lan0
dhclient -4 -1 lan0
```

### Remember a connection on a writable installation

The default is a temporary session on both root types. Only on a [writable root](persistent-root.md), add `--save` when starting a station or AP to have it return on future boots. Starting a session successfully replaces the previous saved profile for that role. A failed connection preserves it.

```sh
omega wifi connect "My WiFi" --save
omega wifi ap "OmegaPI lab" --channel 6 --save
omega wifi profiles
```

You can use either role alone. When both are saved, the station starts first. If that connection fails, the saved local AP can still start. The background restore leaves the serial login available. Check `/run/omega-wifi-start` after startup for `ready` or `failed`, then use `omega wifi status` to inspect the interfaces. If no profiles exist, the boot script does nothing.

Each profile includes the network name and a derived WPA2 key. **Treat that key like a password.** Files under `/etc/omegapi` are readable only by root, and the filesystem is unencrypted. Keep private copies of the disk secure. The helper never imports OpenWrt settings or credentials.

```sh
omega wifi disconnect
omega wifi restore
omega wifi forget station
omega wifi forget ap
```

`disconnect` stops both active sessions but retains saved profiles. `forget` removes saved settings and leaves active sessions running until explicitly stopped. To stop and remove both profiles, run `omega wifi disconnect` and `omega wifi forget all`. Set the correct date before relying on TLS.

## Validation scope

The build checks the hardware configuration, embedded device tree, RAM address ranges, firmware, matching root and kernel, SD path and transfer checksums. QEMU runs the Debian guest with 128 MiB and checks the target commands and language bindings. Tests use two simulated radios, a GPIO bank and a read-only [Dock ISP model](build.md). They exercise the software protocol and leave the MT7688 radio, Ethernet switch, pin controller and physical Dock untested. UART, bus and network data transfers to external devices require physical peers.
