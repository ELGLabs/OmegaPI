# Omega2S hardware results

These observations apply to one MT7688 module with a 128 MiB RAM / 32 MiB NOR configuration, an Onion Arduino Dock 2, a CH340 UART0 console and a 7.44 GiB SDHC card. The original firmware reports the board as an Omega2+. The first experiments used an OpenWrt extroot on the card. Later tests used a dedicated Debian card.

## Dock controls in v0.6.0

We updated an existing v0.5.0 installation over CH340 with the [offline installer](console.md#update-a-persistent-card). The host and board agreed on the 1,815,312-byte package digest. The installer backed up changed application files. Its post-checks found the same SSH and AP processes, certificate, wireless profiles and workspace contents. The Wi-Fi scan through the installed console returned two networks.

The [GPIO Tool](docks.md) backend on Debian 12.15 reported nine profiles and the Arduino Dock 2 map with GPIO18 next to ground. GPIO19 and the ISP signals were excluded from regular outputs. The older installed kernel reported PWM0 on GPIO18 and UART1/2 in serial mode. The inspection left GPIO lines free. The current sketch was left in place.

The Linux 7.4 simulator checked GPIO ownership, active-low RGB, the Power Dock 2 indicator command and a read-only ISP model. The optional ATmega328P sketch was compiled and tested against a simulated serial peer. Physical Expansion Dock RGB, battery readings, external wiring and ATmega pin levels require separate bench tests.

## Console v0.5.0 on a Persistent card

The [in-place update](console.md#update-a-persistent-card) was tested over UART from Console v0.4.2 on Debian 12.15. The 1,776,812-byte archive matched the [published v0.5.0 package](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.5.0) byte for byte. The installer made a backup and restarted the web service. The board stayed powered on with the existing kernel, SD partitions, U-Boot and AVR sketch.

- The board reported Console 0.5.0, all 20 app entries and the expected hardware status. The web Wi-Fi scan returned two nearby networks.
- The AP and SSH processes kept the same PIDs. Wi-Fi profiles, SSH host public key and HTTPS certificate retained their checksums. The saved file listing, sizes and modification times were unchanged.
- No GPIO outputs or Dock reset lines were driven in this update. The [Android and desktop checks](build.md#console-and-cli) used a local HTTPS fixture. The [full-image boot and peripheral tests](https://github.com/ELGLabs/OmegaPI/actions/runs/52048377601) ran in MIPS emulation.

This trial covers the console and CLI. The full v0.5.0 card and matching bootloader still need a physical cold boot. For a board with a working boot pair, use the application update to keep that pair.

## Earlier Persistent card and console

A full card write over UART was verified by reading back all 7,990,149,120 bytes and comparing SHA-256. A normal power cycle booted Debian 12.15 on an ext4 root. The owner joined the AP and connected over SSH. After the console fixes, the owner also confirmed that an Android browser could scan nearby networks and open the apps. A local page loading successfully did not guarantee upstream reception. Check the antenna on custom hardware.

The timings below refer to the earlier RAM overlay.

## Automatic boot from power-on

The [paired U-Boot build](https://github.com/ELGLabs/omega2-bootloader/tree/0ee7d63) started Debian on this board after a complete power cycle. SW_RST was released. The Mac recorded UART0 without sending commands or files. OpenWrt did not run before Debian.

| Time from first UART output | Event |
| --- | --- |
| 0 s | U-Boot reported 128 MiB of DRAM |
| 1 s | The loader checked the first SD partition |
| 14 s | The loader selected the Debian uImage and verified its checksum |
| 19 s | Linux 7.4.0-omegapi started |
| 26 s | The initramfs switched root and invoked Debian init |
| 49 s | The Debian 12.15 mipsel root prompt appeared |

For this build, keep the matching files together on the first ext4 partition under `/omegapi-bookworm/`. The kernel is `omega-<id>.uimg` and the root is `debian12-<id>.sqfs`. The loader pins the ID, kernel length and CRC at build time. Replacing these files with another Actions build can prevent SD boot. With the matched card inserted, apply power normally. The USB–UART adapter is optional for booting. To see the console, connect it before power-on and open UART0 at 115200 8N1. The bootloader's actual rate on this board is closer to 119048 baud. Linux uses 115200.

The installed image came from the same 173,196-byte monitor tested in RAM first. Readback verified the entire 192 KiB boot partition, including the retained tail. The other 33,357,824 bytes matched the pre-update SHA-256, including the environment, factory calibration, OpenWrt and user partition. The pre-existing environment CRC warning persisted. The kernel checksum passed.

The runlevel check confirmed `/usr/sbin/init` as PID 1 and `/dev/mmcblk0p1` mounted with `ro,noload`. The 40 MiB writable overlay still lives in RAM. Use the [separate writable root](persistent-root.md) if changes must survive a restart. The cold boot confirmed the SD branch on one board. The recovery menu and missing-card fallback of this installed build have only been exercised in the model.

## Earlier SD boot with stock U-Boot

The [1005158 build](https://github.com/ELGLabs/OmegaPI/tree/1005158) booted on physical hardware using the [b036a68 RAM reader](https://github.com/ELGLabs/omega2-bootloader/tree/b036a68) and a versioned uImage. The stock bootloader ran the small reader in RAM. The SD card supplied both Linux and the Debian root. This one-time procedure requires a host and SW_RST.

| Time from boot menu | Event |
| --- | --- |
| 0 s | Original U-Boot command line selected |
| 6 s | 6,292-byte RAM reader transferred and verified |
| 45 s | Kernel read from SD and checked against the host CRC32 |
| 51 s | Linux 7.4.0-omegapi started |
| 59 s | Root length and CRC confirmed, pivot_root completed and Debian init executed |
| 82 s | Debian 12.15 mipsel shell and PID 1 confirmed |

The SD read and CRC check took about 39 seconds. The runlevel check reported 29.92 seconds of kernel uptime and 97,888 KiB of available RAM. All 13 groups in `omega status --require-all` were present. `omega-selftest` returned zero. This trial used a read-only SD carrier with a volatile RAM overlay.

## Earlier UART kernel transfer

The hardware build from [af67c81](https://github.com/ELGLabs/OmegaPI/tree/af67c81) ran with the original Onion 4.3.0.3 U-Boot. The one-time loader transferred the 4,072,920-byte uImage to RAM over UART with zero retries. The monitor reported a matching CRC32. Linux then read the 61,243,392-byte SquashFS from the first SD partition, validated its length and CRC, and performed `pivot_root`. The runlevel check reported the following data.

```text
Debian release 12.15
Architecture mipsel
Linux 7.4.0-omegapi
PID 1 executable /usr/sbin/init
Carrier /dev/mmcblk0p1 ext4 ro,noload
Debian squashfs /dev/loop0 lower, tmpfs upper
MemAvailable: 97984 kB
Boot time 29.93
```

The boot time above excludes serial transfer. Both `omega-selftest` and `omega status --require-all` returned zero. An orderly reboot with SW_RST released returned to the original OpenWrt console and extroot. Neither the installed bootloader nor its environment was updated.

## Peripheral tests during the earlier RAM trials

| Interface | Observed on the physical board | Remaining check |
| --- | --- | --- |
| GPIO | Three banks registered. The CLI and `onionGpio` each read back 1 and then 0 on GPIO0. Releasing it restored input mode. | Electrical voltage and external load |
| Pin multiplexing | GPIO18 switched between PWM and input. The CLI rejected switching while exported. GPIO20/21 switched from UART2 to GPIO, then PWM2/3 and back to UART2. | Scope or external UART peer |
| Arduino Dock 2 | Read-only AVRDUDE ISP session identified the ATmega328P as `0x1e950f` and released pins 15, 16, 17 and 19. | External UART data and sketch-specific functions. No programming was attempted. |
| System LED | Brightness read back 0 then 1 and the previous state was restored. | Visual confirmation |
| PWM | PWM0 accepted 1 kHz at 25% duty. The kernel reported period 1,000,000 ns, duty 250,000 ns and enable 1. PWM2 accepted the same values and PWM3 accepted 500 Hz at 50%. An initial cleanup command tried to release pins already in PWM mode. The CLI rejected it. Both PWM channels were explicitly stopped, and the default mux and absence of exported channels were confirmed. | Oscilloscope measurement |
| Wi-Fi | The factory reader obtained calibration, mt76 loaded its firmware, and a temporary WPA2 AP reached AP-ENABLED on channel 6 at 20 MHz. Both hostapd and dnsmasq ran. Both builds started and stopped the temporary AP. The second test confirmed removal of the AP interface, configuration and both processes. | An external station, DHCP lease and traffic over the air |
| Ethernet | The DSA switch registered `lan0` and its MT7628 PHY. No cable link was detected. | Link and traffic to a wired peer |
| I²C / SPI | Adapter 0 registered at 100 kHz, and SPI CS1 appeared at `/dev/spidev0.1`. No flash MTD device was exposed. | Exchange with attached components |
| UART and USB | UART0 carried the console and kernel transfer. Both additional UARTs registered. Linux reported EHCI and OHCI host hubs. | A serial peer on UART1/2 and USB peripherals |
| Input and watchdog | The keys input device and watchdog device registered. | Button event and watchdog reset behaviour |

## SD and rollback

The first RAM probe rejected the journal recovery flag on the OpenWrt extroot with code 2. The paired RAM reader above successfully loaded the new versioned kernel after a second orderly halt. Debian mounted the carrier read-only with journal replay disabled. On the subsequent normal boot OpenWrt reported journal recovery complete.

A later transfer reused 60,751,872 bytes from the earlier read-only image to build a new 61,247,488-byte SquashFS beside it. Reconstruction took 76 seconds, excluding the integrity checks. The updated host checks the UART baud rate echoed by the receiver. An initial mismatch stopped before any image data had been written. After correction, the host copied the root and a separate versioned 4,073,785-byte kernel with zero frame retries. OpenWrt confirmed both SHA-256 values. The older files were retained.

The [U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) has a separate MIPS emulation suite covering relocation, the boot decision, decompression and fallback. The [earlier pinned monitor](https://github.com/ELGLabs/omega2-bootloader/tree/be84e4a) reached the Linux entry point in that model with the same local pair on both clean and pending-journal filesystems. The later revision used in the [physical cold boot](#automatic-boot-from-power-on) includes relocation fixes. See [one-time boot](boot.md) for the stock serial procedure. Additional [software tests](build.md) run on simulated devices and disposable filesystems.
