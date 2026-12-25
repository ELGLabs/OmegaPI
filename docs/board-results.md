# Omega2S hardware results

These observations apply to one MT7688 module with a 128 MiB RAM / 32 MiB NOR configuration, an Onion Arduino Dock 2, a CH340 UART0 console and a 7.44 GiB SDHC card. The original firmware reports the board as an Omega2+. The card also hosts the OpenWrt extroot.

## Booting the kernel and Debian from SD

The [bd308a1 build](https://github.com/ELGLabs/OmegaPI/tree/bd308a1) booted on physical hardware using the [6432485 RAM reader](https://github.com/ELGLabs/omega2-bootloader/tree/6432485) and a versioned uImage. The stock bootloader ran the small reader in RAM. The SD card supplied both Linux and the Debian root. The board still needs a host and SW_RST to select this boot path.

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

The hardware build from [f20e4ea](https://github.com/ELGLabs/OmegaPI/tree/f20e4ea) ran with the original Onion 4.3.0.3 U-Boot. The one-time loader transferred the 4,072,920-byte uImage to RAM over UART with zero retries. The monitor reported a matching CRC32. Linux then read the 61,243,392-byte SquashFS from the first SD partition, validated its length and CRC, and performed `pivot_root`. The runlevel check reported the following data.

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

## Peripherals across the two physical boots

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

The [U-Boot fork](https://github.com/ELGLabs/omega2-bootloader) has a separate MIPS emulation suite covering the boot decision, decompression and fallback. The [pinned monitor](https://github.com/ELGLabs/omega2-bootloader/tree/b22c168) reached the Linux entry point in that model with the same local pair on both clean and pending-journal filesystems. It has not been installed on this board. **Normal unattended power-on still starts OpenWrt.** See [one-time boot](boot.md) for the serial procedure. Additional [software tests](build.md) run on simulated devices and disposable filesystems.
