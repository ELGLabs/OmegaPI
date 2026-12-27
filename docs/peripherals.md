# Omega2 hardware on Debian 12

Start with the [Dock selector and header diagrams](docks.md). This image targets the MT7688 with 128 MiB RAM. The initial profile is **Onion Arduino Dock 2 with an ATmega328P**. The tools use the Linux GPIO, SPI, I²C, PWM, LED, input, serial, Ethernet and wireless drivers. They require a root console. On v0.3.0 and later, [replace both public passwords](install.md#first-boot) before use.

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
| General I/O | `/dev/gpiochip0` and bank 1 | Use `omega dock info` for the pin list and `omega mux get` for shared pads. Availability depends on the carrier and running kernel. |
| System LED | `/sys/class/leds/amber:system` | GPIO44, active low |
| SW_RST | `/dev/input/event*` | GPIO38, active high. Reports KEY_RESTART. No factory reset handler in Debian. |
| PWM0 | `/sys/class/pwm/pwmchip*/pwm0` | GPIO18. PWM2 and PWM3 share GPIO20 and 21 with UART2. PWM1 uses GPIO19 on compatible profiles. The Arduino Dock 2 profile reserves GPIO19. |
| UART0 | `/dev/ttyS0` | Console, GPIO12/13 at 115200 8N1 |
| UART1 | `/dev/ttyS1` | Arduino Dock, GPIO45/46 |
| UART2 | `/dev/ttyS2` | GPIO20/21 |
| I²C | `/dev/i2c-0` | GPIO4/5 at 100 kHz. Shared with the Dock. |
| SPI | `/dev/spidev0.1` | CS1 on GPIO6, clock and data on 7–9. Half duplex. CS0 belongs to NOR. |
| Dock ISP | `avrdude` with `omegadock` | SCK 15, MOSI 16, MISO 17, inverted reset 19 |
| Wi-Fi | `wlan0` and `ap0` | MT7628 WMAC with mt76 and per-board calibration |
| Ethernet | `lan0` and CPU link `eth0` | Only port 0. EPHY1–4 share the SD pads. |
| Storage | `/dev/mmcblk0p1` | Read-only Debian carrier. The kernel uses the SDXC pin group. |
| USB host | EHCI/OHCI | Mass storage, USB serial, HID, UVC and USB audio drivers are built in. |

Observe the [Onion special pin requirements](https://docs.onion.io/omega2-docs/using-gpios.html). The Omega pins use 3.3 V logic. Do not wire 5 V Arduino outputs directly to the module. Preserve GPIO11 and the boot strap levels. Do not assign the shared flash pins or SW_RST as free outputs. No flash MTD device is registered. The read-only SPI driver caches just the first KiB of the factory partition for calibration and MAC cells.

## GPIO, LED and PWM

Only use outputs on a known, unloaded pin or a compatible circuit. The [amber LED](https://docs.onion.io/omega2-docs/the-omega-led.html) supports Linux heartbeat and timer triggers. Morse blinks once in userspace and restores the previous LED mode. Timing is approximate. Use up to 48 letters, digits or spaces, with a maximum of 30 seconds per message.

```sh
omega led heartbeat
omega led timer --on-ms 500 --off-ms 120
omega led morse SOS --unit-ms 150
omega led on
omega gpio get 0
omega gpio set 0 1
omega gpio get 0
omega gpio set 0 0
omega gpio release 0
omega mux set pwm0 pwm
omega pwm set 1000 25
omega pwm off
omega mux set pwm0 gpio
```

`set` holds the value after the command exits. `release` returns a pin owned by the CLI to input. Raw `gpiod` tools support line inspection and edge events. Global GPIO numbers are fixed on this board to keep Bookworm AVRDUDE's legacy interface usable. Other GPIO users should prefer the character device. Use `python3` with `gpiod`, `smbus`, `spidev` or `serial` for applications.

### Switch expansion functions

The current kernel supports [ten switchable groups](docks.md#change-a-group-of-pins). GPIO18 and GPIO19 start as GPIO. Older kernels can start GPIO18 in PWM mode. GPIO20 and GPIO21 start as UART2. Stop users of those interfaces before changing their mode. Release exported lines and turn off the PWM channel before switching back. The kernel uses explicitly named pinctrl states and refuses to take GPIO lines held by other applications. Reboot restores the board defaults.

```sh
omega mux get
omega mux set pwm0 gpio
omega gpio input 18
omega gpio get 18
omega gpio release 18
omega mux set uart2 pwm23
omega pwm set 1000 25 --channel 2
omega pwm off --channel 2
omega mux set uart2 uart
```

`omega mux set uart2 gpio` releases both UART2 pins for general I/O. On the new kernel, `omega mux set uart1 gpio`, `omega mux set i2c gpio` and `omega mux set spi_cs1 gpio` switch other shared lines. UART0, NOR clock and data lines, SD, the system LED and the reset button remain fixed. The tools do not use `/dev/mem`.

### Check the board without changing settings

On the development branch, run `onion doctor` in UART or SSH. It reports persistent or RAM mode, free space, available memory, the selected Dock, pins in GPIO mode and local service status. A Dock profile describes your selection. It cannot identify the physical carrier. The Wi-Fi check uses local link and route data, so it cannot confirm Internet access.

Use `onion -j doctor` for JSON. The report omits network names, hostnames, IP and MAC addresses and credentials. A missing service can appear as unknown on an older card.

### Compressed memory on the development image

New full builds provide 32 MiB of logical swap on `/dev/zram0`. The kernel compresses pages in memory as needed. This does not allocate 32 MiB at boot or write swap to the card. Run `swapon --show`, `zramctl` or `onion doctor` to check it. The helper skips an existing swap configuration and continues boot if zram is unavailable.

To opt out on a Persistent card, create `/etc/omegapi/no-zram` and reboot. Remove that marker and reboot to enable the helper again. A console-only update leaves this feature unchanged. The supported board models still require 128 MiB RAM.

### Onion command compatibility

These entry points cover common [GPIO commands](https://docs.onion.io/omega2-docs/using-gpios.html) and [pin multiplexing](https://docs.onion.io/omega2-docs/pin-multiplexing.html). They call the same Linux interfaces and apply the same pin restrictions as `omega`.

| Command | Supported forms |
| --- | --- |
| `gpioctl` | `dirin`, `dirout`, `dirout-high`, `dirout-low`, `get`, `set`, `clear`, `release` followed by the pin number |
| `gpioIrq PIN` | Development branch. Watch a free input for both edges until Ctrl+C. See [Onion’s example](https://github.com/OnionIoT/gpioIrq). |
| `fast-gpio` | `set-input PIN`, `set-output PIN`, `get-direction PIN`, `read PIN`, `set PIN 0` or `set PIN 1`, `release PIN` |
| `fast-gpio pwm PIN HZ PERCENT` | Software PWM in GPIO mode. For compatibility with older cards, pads 18–21 can also use a selected hardware PWM mode. Use `omega pwm off --channel N` to stop hardware PWM. |
| `omega2-ctrl gpiomux` | `get`, `set pwm0 gpio`, `set pwm0 pwm`, `set uart2 uart`, `set uart2 gpio`, `set uart2 pwm23` |
| `arduino-dock` | Same subcommands and write confirmation as `omega arduino` |

`dirout` and `set-output` start low. Use `dirout-high` for an initial high level.

### GPIO scripts on the development branch

Use `fast-gpio -q` for silent success or `-u` to read the [Onion JSON fields](https://github.com/OnionIoT/fast-gpio/tree/2da7fb642e25d5af24cea293e109da551cb57895). For example, `fast-gpio -u read 2` returns `{"cmd": "Read", "pin": 2, "val": "1"}` on a high input with normal polarity. A failed command still reports an error and exits nonzero.

`omega gpio polarity 2` reports the current interpretation. Use `omega gpio active-low 2` to make a low level read as 1, or `omega gpio active-high 2` to return to normal. The setting applies to reads and writes until you release the line. Stop software PWM before changing polarity. Python supports the [Onion GPIO calls](https://github.com/OnionIoT/onion-gpio-sysfs/tree/3e9fd2d232b5b764f69f831695a0fb9e3a853b2b) `setActiveLow()`, `setActiveHigh()`, `getActiveLow()` and `setOutputDirection(initial=0)`. A polarity query leaves a free pin unclaimed.

### Watch a button or sensor on the development branch

Use a free input with a defined idle level. Check the selected Dock and mux first. A line already exported by an application, PWM, 1-Wire or another watcher stays with its owner. `gpioIrq 2` and `omega gpio watch 2` wait for both edges on GPIO2. Press Ctrl+C to stop.

For a bounded sample, the following command stops after two rising edges or ten seconds. Each JSON line includes the pin, edge, value and kernel timestamp in nanoseconds. A timeout without an edge prints nothing. Time is relative to boot.

```sh
omega gpio watch 2 --edge rising --count 2 --timeout 10 -j
```

The watcher uses Debian's libgpiod. It releases the line on exit. It does not run a command when the pin changes.

### Software PWM

Use **PWM Control → Software PWM** or `fast-gpio pwm 14 50 25` for a 50 Hz, 25% duty cycle on a free GPIO14. This is for indicator LEDs. Linux scheduling affects timing. Use hardware PWM for precise timing and servos.

Software PWM accepts free outputs in GPIO mode, integer frequencies from 1 to 1000 Hz and integer duty cycles from 0 to 100%. Both phases of a pulse must last at least 100 µs. At 0% or 100% the pin holds a constant level. `fast-gpio set 14 0` stops the worker and holds the output low. `fast-gpio release 14` returns the line to input.

## Python 3 compatibility

Debian includes the native `gpiod`, `smbus`, `spidev` and `serial` modules. The following adapters cover common Onion Python 3 calls. They are installed by the image build. Imports do not open devices or change pins. Use these examples only with the indicated pin free or a suitable peripheral attached.

### GPIO

The [Onion GPIO API](https://docs.onion.io/omega2-docs/gpio-python-module.html) uses the same allowed GPIOs and ownership checks as the command line. Configure the mux first for shared pins. A setter returns 0 on success and −1 on failure. Read operations raise an exception on access or device errors.

```python
import onionGpio

pin = onionGpio.OnionGpio(2)
try:
    if pin.setOutputDirection(1) != 0:
        raise RuntimeError("GPIO2 unavailable")
    print(pin.getDirection(), pin.getValue())
    if pin.setValue(0) or pin.setInputDirection():
        raise RuntimeError("Failed to return GPIO2 to input")
finally:
    pin.release()
```

### I²C

The [Onion I²C API](https://docs.onion.io/omega2-docs/i2c-python-module.html) supports `OnionI2C(adapter=0)`, `readBytes`, `writeByte`, `writeBytes` and `write`. Register addresses are one byte. The adapter uses the kernel's I²C device interface with a repeated start for a register read. Use ordinary 7-bit addresses from 0x08 through 0x77. Writes return 0 on success or 1 on failure. Reads return a list of byte values or raise an exception. The example assumes your device responds at 0x2A and provides a readable register at 0x10.

```python
from OmegaExpansion import onionI2C

bus = onionI2C.OnionI2C()
print(bus.readBytes(0x2A, 0x10, 2))
```

### SPI

For Onion's [half-duplex xfer3](https://github.com/OnionIoT/python-spidev#xfer3---half-duplex-spi-transaction) call convention, change the import to the following. The Debian `spidev` package keeps its standard API. Use SPI mode 0, 8-bit words and CS1. The optional arguments after the read length are speed in Hz, delay in microseconds and bits per word. The two phases share one chip-select assertion. This example assumes a device which accepts 0x42 as a read command.

```python
from OmegaExpansion import onionSpi as spidev

with spidev.SpiDev(0, 1) as target:
    print(target.xfer3([0x42], 2, 500000))
```

The helper accepts one to 4096 bytes in each phase and 100 kHz to 10 MHz. It only opens `/dev/spidev0.1`. Keep CS0 reserved for the boot flash.

## Arduino Dock 2

For the optional digital, analog and PWM bridge on the ATmega headers see [Arduino pin control](docks.md#arduino-dock-2).

The [Dock wiring](https://docs.onion.io/omega2-docs/arduino-dock-2.html) allows serial operation and ISP. Select the sketch's actual baud rate. Exit picocom with Ctrl-A then Ctrl-X. The serial terminal does not require programming the AVR.

```sh
omega arduino serial 115200
omega arduino signature
omega arduino backup /tmp/flash.hex
omega arduino verify /tmp/flash.hex
```

An ISP session resets the microcontroller temporarily. Signature, backup and verify use AVRDUDE's no-write mode. A healthy ATmega328P returns `0x1e950f`. The separate `omega arduino reset` command pulses GPIO19. The flash backup captures program memory only. Copy it off the RAM overlay before powering down.

For intentional ISP programming, see `omega arduino flash --help`. A write requires an explicit erase flag and a valid Intel HEX file. Flash and any Arduino bootloader can be erased, and EEPROM can be lost depending on fuses. This tool does not write fuse or lock settings. Ordinary boot and self-test leave the sketch alone.

## USB data drives

On the full image, plug in a USB drive, wait a few seconds and run `omega-usb list`. Like [Onion firmware 0.3.4](https://docs.onion.io/omega2-docs/usb-storage.html), the mount point is `/mnt/<partition>`. Look in **System → USB storage** or run the commands below. Replace `sda1` with your data partition.

```sh
omega-usb list
ls -la /mnt/sda1
omega-usb unmount sda1
```

The monitor mounts FAT, exFAT and ext4 partitions read-only. It disables execution, device files and set-ID bits. An ext4 mount skips journal replay. The monitor skips the running root disk, the boot card and existing mounts. It never runs files on a drive. Use `lsblk -f` and `findmnt /` to identify devices. An unpartitioned stick needs manual setup.

To **write** to an identified, trusted data partition, unmount it first. After the copy, leave the directory and unmount it before disconnecting the drive.

```sh
omega-usb mount sda1 --write
# Copy your files to /mnt/sda1 here.
omega-usb unmount sda1
```

Use `omega-usb mount sda1` to mount it read-only again. To disable automatic mounting, create `/etc/omegapi/no-usb-automount` on a Persistent card. Removing that file enables it again. The marker affects future attachments. See `/run/omega-usb.log` for diagnostics. A [USB root](persistent-root.md) is always a separate boot decision.

## Wi-Fi and Ethernet

OmegaPI follows Onion's [AP naming and addressing](https://docs.onion.io/omega2-docs/the-omega-and-wireless-connectivity.html), [initial Wi-Fi passphrase](https://docs.onion.io/omega2-docs/first-time-setup-command-line.html) and [SSH login](https://docs.onion.io/omega2-docs/connecting-to-the-omega-terminal.html). See [first boot](install.md#first-boot) for the exact prompts.

- Join `Omega-XXXX` on 2.4 GHz. The suffix is the last four hexadecimal digits of `wlan0`’s MAC in uppercase.
- `ap0` uses WPA2-PSK/CCMP on channel 6 by default. Clients are isolated. DHCP leases `192.168.3.100` through `192.168.3.150`. When a saved router supplies a default route on `wlan0`, the Omega shares it with clients on `ap0` using IPv4 NAT. Clients get `192.168.3.1` as their gateway and DNS server. Without an upstream route the AP stays local.
- SSH accepts `root` on `192.168.3.1:22` via `ap0` only. A separate nftables rule rejects access to this socket through any other interface. SSH forwarding is disabled.
- Run `omega wifi passwd` and enter a new 8–63 character printable ASCII passphrase twice. Reconnect after the AP restarts. Persistent saves it automatically. To change your Debian password later, run `passwd`.

### Connect the Omega to a router

For the web setup, see [Share your router’s Internet connection](console.md#share-your-routers-internet-connection). Use **UART0** for these commands. Stopping the AP also stops its SSH listener. Pick an upstream network outside `192.168.3.0/24`.

```sh
omega wifi status
omega wifi ap-stop
omega wifi connect "My WiFi"
omega wifi ap "OmegaPI lab" --channel 6
```

The last two commands ask for hidden passphrases. The station uses DHCP unless given `--no-dhcp`. Start it first so the AP can follow the router’s channel. The radio operates on one channel at a time. Check local radio rules and `iw reg get` before transmitting.

### Ethernet modes

Run `onion ethernet check` to inspect the current and saved modes of `lan0`. The port starts unconfigured until you choose a mode. A **Persistent** card saves a successful selection for future boots. A RAM image keeps it for the session. Use `onion -t ethernet host` for a temporary change on either image.

Run `onion ethernet off` to stop a mode and remove the saved choice. Use `onion -t ethernet off` to stop it until the next boot. Stop the current mode before switching or changing Wi-Fi. If another program owns the port, leave it in place. The saved setting is tried after Wi-Fi startup. A connected station takes precedence over a wired uplink. If the cable was absent at boot, connect it and repeat the command.

| What you connect to the RJ45 port | Command | Result |
| --- | --- | --- |
| A network with a DHCP server | `onion ethernet client` | The board requests an IPv4 lease. Stop the Wi-Fi station first. |
| An upstream router | `onion ethernet router` | With just the Omega AP active, obtain a wired lease and share it with AP clients. Reconnect clients to refresh DHCP. |
| One computer on an isolated cable | `onion -t ethernet host` | Serve local leases from 192.168.100.100 to 192.168.100.150 for 12 hours. No Internet gateway is advertised. |
| One computer that needs Wi-Fi Internet | `onion ethernet bridge` | After joining a Wi-Fi router, give the wired computer a lease, DNS and IPv4 NAT through the Wi-Fi station. The AP can remain active. |

Use host and bridge only on a private, isolated link with no other DHCP server. Both use 192.168.100.0/24. Change a conflicting subnet first. The bridge command provides routed Internet access, without a transparent Layer 2 bridge. SSH and the console remain on the AP.

For manual configuration, attach the RJ45 adapter and cable first. Put the IP address on the external port. Choose either the mode commands or manual control for the same port.

```sh
ip link set eth0 up
ip link set lan0 up
ethtool lan0
dhclient -4 -1 lan0
```

### Remember a connection on a writable installation

On a [writable root](persistent-root.md), add `--save` to remember a new station or AP. Run this example from UART0. Stopping Wi-Fi disconnects SSH.

```sh
omega wifi disconnect
omega wifi connect "My WiFi" --save
omega wifi ap "OmegaPI lab" --channel 6 --save
omega wifi profiles
```

You can use either role alone. When both are saved, the station starts first. If that connection fails, the saved local AP can still start. The background restore leaves the serial login available. Check `/run/omega-wifi-start` after startup for `ready` or `failed`, then use `omega wifi status` to inspect the interfaces. After `omega wifi forget all` on Persistent, no AP reappears on reboot.

On the development branch, `omega wifi connect NAME --save` moves a successful connection to the top and preserves other saved profiles. With multiple enabled networks, restore tries visible WPA2 networks in saved order before hidden or missing ones. When an AP is saved, the station scan, association and DHCP share a 90-second budget. Starting the AP and local services takes additional time. A saved Ethernet router or client takes priority over a Wi-Fi uplink. To turn off the entire radio from a running AP, use `omega wifi reload --allow-ap-stop` from UART after committing the radio setting.

When multiple routers use the same name, `wifisetup --no-reload edit -ssid Home -bssid 02:00:00:00:00:01` selects one radio. Replace the example with your router's BSSID. Use `-bssid auto` to allow roaming again. Both preserve the saved passphrase. Run `wifi reload` to apply. The direct command `omega wifi connect` also accepts `--bssid`.

`wifi -j status` shows the active AP channel, router address, default route and any overlapping subnet. These local checks do not contact outside sites. If `overlap` is true, [change the AP address](console.md#change-the-access-point-address). Changing the Wi-Fi password now preserves the preferred offline channel even while the AP follows a router.

Each profile includes the network name and a derived WPA2 key. **Treat that key like a password.** Files under `/etc/omegapi` are readable only by root, and the filesystem is unencrypted. Keep private copies of the disk secure. The helper never imports OpenWrt settings or credentials.

```sh
omega wifi disconnect
omega wifi restore
omega wifi forget station
omega wifi forget ap
```

`disconnect` stops both active sessions but retains saved profiles. `forget` removes saved settings and leaves active sessions running until explicitly stopped. To stop and remove both profiles, run `omega wifi disconnect` and `omega wifi forget all`. Set the correct date before relying on TLS.

## Validation scope

For the MT7688 and Arduino Dock 2, see [what was measured on the board](board-results.md).

The build checks the hardware configuration, embedded device tree, RAM address ranges, firmware, matching root and kernel, SD path and transfer checksums. QEMU runs the Debian guest with 128 MiB and checks the target commands and language bindings. Tests use three simulated radios, a GPIO bank and a read-only [Dock ISP model](build.md). These tests check software behaviour independently of the physical trials. UART, bus and network data transfers to external devices require physical peers.
