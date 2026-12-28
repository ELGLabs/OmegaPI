# Omega2S hardware results

These observations apply to one MT7688 module with a 128 MiB RAM / 32 MiB NOR configuration, an Onion Arduino Dock 2, a CH340 UART0 console and a 7.44 GiB SDHC card. The original firmware reports the board as an Omega2+. The first experiments used an OpenWrt extroot on the card. Later tests used a dedicated Debian card.

## Console trial before v0.7.0

On 28 December 2026, the [development build](https://github.com/ELGLabs/OmegaPI/commit/70366c1d7edb061128f879dd1c1b92cbf6fc0fae) updated the v0.6.0 applications over UART. The 1,824,896-byte archive matched the [Actions package](https://github.com/ELGLabs/OmegaPI/actions/runs/52200399703). The board kept its custom boot files, Debian 12.15 installation and Arduino sketch. The installer verified a rollback plan for 29 application entries. We left the update installed.

- The web service restarted and served the console over HTTPS. The SSH and AP processes, saved Wi-Fi configuration and certificate stayed unchanged.
- The desktop listed 20 apps. The Arduino Dock 2 profile reported ten pin groups and kept GPIO19 reserved. No outputs were driven during this check.
- With a router connected, the web backend found two networks in 10.4 seconds. The reported station signal was −86 dBm. The sharing service was active. This check did not measure Internet throughput on a phone.

This trial preceded the final version bump. The public v0.7.0 card and bootloader pair still need a physical boot test.

## Dock controls in v0.6.0

We updated an existing v0.5.0 installation over CH340 with the [offline installer](console.md#update-a-persistent-card). The 1,815,312-byte package matched the [public v0.6.0 download](https://github.com/ELGLabs/OmegaPI/releases/tag/v0.6.0) byte for byte. The installer backed up changed application files. Its post-checks found the same SSH and AP processes, certificate, wireless profiles and workspace contents. The Wi-Fi scan through the installed console returned two networks.

### Physical test on Arduino Dock 2

The [GPIO Tool](docks.md) backend reported nine profiles and the correct ground contact beside GPIO18. The profile excluded GPIO19 and the ISP signals from general outputs. On the original kernel, GPIO0–3 each read back low and high through the CLI and returned to input. GPIO18 started in PWM mode.

For a one-time trial, we built [the v0.6.0 kernel source](https://github.com/ELGLabs/linux/commit/faea73c74a702f065f3761fe9ad72744c3bf44bb) against the existing card's `bbdfc2e558a56b07` carrier. U-Boot received 4,339,102 bytes over UART without retries and verified CRC32 `6b4d9de7`. Linux 7.4 started Debian 12.15 with SysV init as PID 1 and the existing writable root on `/dev/mmcblk0p2`. The boot check reported 22.07 seconds after kernel launch. This excludes the nine-minute UART transfer.

| Check | Observed on this board |
| --- | --- |
| Pin controller | Ten groups advertised 25 states in total. GPIO18 and GPIO19 started in GPIO mode. |
| GPIO18 / PWM0 | Low, high and low read back correctly. PWM0 reported 1 kHz and 25% duty. The CLI rejected switching with an active GPIO or PWM owner. |
| I²C, SPI CS1, UART1 and UART2 | GPIO4/5, 6, 45/46 and 20/21 switched to input, returned a value, released and switched back. Shared ATmega outputs were left undriven by the Omega. |
| I²S and UART2 | The I²S group accepted I²S and PCM. UART2 accepted GPIO and PWM23. All tested groups returned to their boot modes. |
| End state | No exported GPIOs or PWM channels. AP, web and SSH were available. The ATmega sketch, SD boot files and SPI NOR were left in place. |

### Subsequent automatic boot on the existing card

On 27 December 2026 we built a matching U-Boot from [the pinned source](https://github.com/ELGLabs/omega2-bootloader/commit/0ee7d63797a7425095e9e56672ea9ce8f3a7fb8e) for that same kernel and carrier. The new monitor first loaded the kernel from SD in a RAM trial. After installation we verified the full 192 KiB monitor and the unchanged 33,357,824 bytes beyond it. With the SD card inserted and no button pressed, the serial console reached Debian login in about 42 seconds from the first boot output. PID 1 was SysV init and the writable root remained on partition 2.

An earlier RAM trial had stopped responding after a wireless MCU timeout. During the later 70-minute check, the station reconnected several times at a weak signal but no MCU timeout or storage error was reported. The web console, SSH, DHCP and sharing state were available. Installing Debian chrony on that older root restored the clock and outbound HTTPS. The clock client was checked while running. A further restart to test its startup was not performed.

This was a **custom pair**. The public v0.6.0 card has carrier ID `13c9aa8ba83d14fd`. Its full boot pair and subsequent development builds still need physical testing.

The [successful build](https://github.com/ELGLabs/OmegaPI/actions/runs/52081278787) used the exact signed tag commit. The separate tag job hit the original five-minute disk-test deadline. The [release job](https://github.com/ELGLabs/OmegaPI/actions/runs/52097577129) verified the build and all 14 uploads. GitHub denied the final publish operation to the workflow token. A maintainer session completed publication of the verified draft. A second download confirmed both card checksums, matching U-Boot and kernel revisions and the same DTB as the RAM trial. [Subsequent CI](https://github.com/ELGLabs/OmegaPI/actions/runs/52090463101) passed with separate guest command deadlines and the additional DTB and AVR checks.

### Emulation and limits

The Linux 7.4 simulator checked GPIO ownership, active-low RGB, the Power Dock 2 indicator command and a read-only ISP model. Android 16 WebView showed the Vietnamese Dock selector, the two ground contacts on Power Dock and the output confirmation dialog. The 16 MHz ATmega328P sketch was compiled and run in AVR8js 0.21.2. Digital I/O on D2–D13 and A0–A3, four simulated ADC inputs and three PWM duties on D3, D5, D6, D9, D10 and D11 passed. Another simulator, simavr, agreed on digital and ADC tests but did not reproduce all six PWM waveforms.

No meter, oscilloscope, attached sensor or second physical Dock was used. Electrical levels, waveform accuracy, external bus transactions and battery measurements require separate bench tests.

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
