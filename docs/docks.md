# Find the right GPIO

**Start with the name printed on your Dock.** In [GPIO Tool](console.md), choose **Connected Dock** and press **Use this Dock**. Confirm only if the name matches your hardware. The initial setting is **Arduino Dock 2**. There is no reliable automatic Dock detection.

Select a contact to see what it does. A green contact allows GPIO access. Blue contacts share a bus. Select a function and review all the pins in the group before pressing **Switch**. On narrow screens the top and bottom rows appear as two labelled columns, starting with 5V and GND.

![The Arduino Dock 2 expansion header in GPIO Tool on a simulated board](images/gpio-dock.png)

On the command line, these commands only list information.

```sh
omega dock list
omega dock get
omega dock info
omega2-ctrl gpiomux get
```

To change the profile, for example on an **Expansion Dock**, run `omega dock set expansion --confirm`. This records the choice in `/etc/omegapi/dock`. It does not touch the pins. The Persistent image keeps this setting across restarts. On the RAM image select the profile again after rebooting. Release active outputs, turn off PWM and 1-Wire and return buses to their default modes before switching. Always turn off the power before moving the module.

## Identify your connector

| Board | Profile | What is connected |
| --- | --- | --- |
| [Arduino Dock 2](https://docs.onion.io/omega2-docs/arduino-dock-2.html) | `arduino-2` | 30 contacts. GPIO19 resets the ATmega. GPIO15–17 belong to its programmer. |
| [Expansion Dock](https://docs.onion.io/omega2-docs/expansion-dock.html) | `expansion` | 30 contacts, GPIO18 and 19, active-low RGB LED. |
| [Power Dock](https://docs.onion.io/omega2-docs/power-dock.html) | `power` | 30 contacts. GPIO16, 18 and 19 serve the battery indicator. |
| [Power Dock 2](https://docs.onion.io/omega2-docs/power-dock-2.html) | `power-2` | 30 contacts, GPIO18 and 19, battery indicator on GPIO16, voltage ADC at I²C 0x4d. |
| [Breadboard Dock](https://docs.onion.io/omega2-docs/breadboard-dock.html) | `breadboard` | Two rows of 16. GPIO Tool shows the Omega socket viewed from above. |
| [Mini Dock](https://docs.onion.io/omega2-docs/mini-dock.html) | `mini` | No 30-pin header. Check any direct connection against the module drawing. |
| [First Arduino Dock](https://github.com/OnionIoT/Onion-Hardware/blob/9d0aa888e28d08765773372775a8133c585c7656/Schematics/Omega-Arduino-Dock.pdf) | `arduino` | Legacy serial selector. The Dock 2 programmer and 30-contact map are disabled. |
| [Omega2 / Omega2+](https://docs.onion.io/omega2-docs/hardware-prep-no-dock.html) | `omega2` | Module socket, two rows of 16. |
| [Omega2S / Omega2S+](https://docs.onion.io/omega2-docs/omega2s.html) | `omega2s` | Three module edges. Check your carrier schematic before using any pad. |

Profiles describe wiring. The Debian image requires a **128 MiB** board with a working SD interface. A pin number in a command refers to the MT7688 GPIO number. It is independent of the connector position, the Linux bank offset and the Arduino pin number.

### 30-pin expansion header

Read across in the [original diagram orientation](https://docs.onion.io/omega2-docs/expansion-dock.html#the-expansion-header-3). Check the labels on your own board. The first column has 5V above GND. Numbers in this table are GPIOs.

| Position | Top row | Bottom row |
| --- | --- | --- |
| 1 | 5V | GND |
| 2 | 11 · reset button supply | 3.3V |
| 3 | USB D+ | N/C |
| 4 | USB D− | 3 · I²S CLK |
| 5 | Ethernet TX− | 2 · I²S WS |
| 6 | Ethernet TX+ | 46 · RX1 |
| 7 | Ethernet RX− | 45 · TX1 |
| 8 | Ethernet RX+ | 9 · SPI MISO |
| 9 | 18 · PWM0 **or GND on Power Dock 1** | 8 · SPI MOSI |
| 10 | 19 · PWM1 **or GND on Arduino Dock 2 and Power Dock 1** | 7 · SPI CLK |
| 11 | 4 · SCL | 6 · SPI CS1 |
| 12 | 5 · SDA | 1 · I²S SDO |
| 13 | GND | 0 · I²S SDI |
| 14 | 5V | RST · hardware reset |
| 15 | 3.3V | GND |

**Use 3.3 V logic on the Omega side.** The 5 V contacts are supply rails. Never apply 5 V to a GPIO. Keep GPIO11 high for the reset switch. The button on GPIO38 is separate from hardware RST. Follow Onion's [boot strap requirements](https://docs.onion.io/omega2-docs/using-gpios.html), especially on GPIO1, 6–8, 12, 36 and 45. A pin that works after boot can still affect the next start.


## Try a free input

With nothing connected to GPIO0, select **GPIO0 → Input → Read**. An unconnected input can float. For a repeatable test, connect a 10 kΩ resistor from GPIO0 to GND while the board is off, then start Debian and read again. Expect **Low**. Disconnect power before changing the wiring.

```sh
fast-gpio set-input 0
fast-gpio read 0
fast-gpio release 0
```

## Change a group of pins

The [OmegaPI kernel](https://github.com/ELGLabs/linux/blob/OmegaPI/arch/mips/boot/dts/ralink/omegapi.dts) uses the [Onion 0.3.4 b259 defaults](https://github.com/OnionIoT/source/blob/8c8c87ef8f1c584543ae69396a958e9c365b5d90/target/linux/ramips/dts/OMEGA2.dtsi) for the two PWM pads. Both start in GPIO mode. Switching a group changes every listed pad until reboot.

| Group | GPIOs | Default | Other pad functions |
| --- | --- | --- | --- |
| `i2s` | 0, 1, 2, 3 | gpio | i2s, pcm |
| `i2c` | 4, 5 | i2c | gpio |
| `spi_cs1` | 6 | spi_cs1 | gpio, refclk |
| `spi_s` | 14–17 | gpio | spi_s, pwm01_uart2 |
| `pwm0` | 18 | gpio | pwm |
| `pwm1` | 19 | gpio | pwm |
| `uart2` | 20, 21 | uart | gpio, pwm23 |
| `refclk` | 37 | gpio | refclk |
| `ephy` | 43 | gpio | ephy |
| `uart1` | 45, 46 | uart | gpio, pwm01 |

Run `omega2-ctrl gpiomux get` to see what your profile and running kernel allow. The active setting appears in brackets. The read-only groups include UART0, WLED, the shared SPI lines and SD. Moving CS1 does not release SPI CLK, MISO or MOSI. The pin switch does not install a PCM, I²S or SPI slave driver. Reassigning a bus can interrupt connected devices even when no program has the device open.

For example, with GPIO18 free on your Dock, enable PWM0, run it at 1 kHz and 25% duty, then stop it and return to GPIO mode.

```sh
omega2-ctrl gpiomux set pwm0 pwm
onion pwm 0 25 1000
onion pwm 0 disable
omega2-ctrl gpiomux set pwm0 gpio
```

[Hardware PWM](https://docs.onion.io/omega2-docs/generating-pwm-signals.html) uses channels 0–3. PWM1 on GPIO19 requires a compatible Dock. PWM2 and PWM3 use the Omega2S pads 20 and 21. The software rejects conflicting routes. On Arduino Dock 2, RX1 and the two shared I²C lines are input-only in GPIO mode. Power Dock 2 also keeps shared I²C pads input-only. Raw Linux tools bypass the Dock profile. Always check the actual wiring.

An [application-only update](console.md#update-a-persistent-card) keeps the installed kernel. Older kernels expose fewer switches and can start GPIO18 in PWM mode. Use the matching [full image and UART trial](install.md#try-debian-over-uart) for all ten groups.

## Dock controls

### Expansion Dock

The [RGB LED](https://docs.onion.io/omega2-docs/expansion-dock.html) uses GPIO17 for red, GPIO16 for green and GPIO15 for blue. Low turns each channel on. Choose a color in **GPIO Tool**, or run these commands on the Expansion Dock.

```sh
omega dock set expansion --confirm
expled 0xf21133
expled 0x000000
expled release
```

The software PWM helper converts each 8-bit component to a duty percentage. Scheduling affects brightness and timing.

### Power Dock

On the **first model**, select `omega dock set power --confirm`. Run `power-dock -l` to light the indicator and read the level from GPIO18 and GPIO16. The four steps run from 1/4 to 4/4. The indicator pulses GPIO19.

On **Power Dock 2**, select `omega dock set power-2 --confirm`. The indicator uses GPIO16. Read voltage with `power-dock2 -j`. Use `power-dock2 -p --indicator` to show the voltage ratio and light the LEDs, or `power-dock -q2` to light the LEDs alone. The ratio is relative to 4.2 V and does not estimate remaining run time. The timing and truth table follow the [Onion Power Dock utility](https://github.com/OnionIoT/power-dock/tree/01c7c611ca2ec61ea5b9e33312cdc58a60fd0dba).


### Arduino Dock 2

Keep the default `arduino-2` profile. **GPIO Tool** controls the Omega pins. **Arduino Dock** shows the separate ATmega328P headers. The existing [serial monitor and ISP commands](peripherals.md#arduino-dock-2) work with your own sketch. Opening the app leaves the ATmega alone.

| ATmega header | Connected signal |
| --- | --- |
| D0 / D1 | UART1 from Omega GPIO45 / 46 |
| D11 / D12 / D13 | MOSI / MISO / SCK from GPIO16 / 17 / 15 during ISP |
| A4 / A5 | SDA / SCL from GPIO5 / 4 |
| RESET | GPIO19 through the Dock reset circuit |

**Optional direct pin control** requires the [OmegaDockGPIO sketch](../examples/OmegaDockGPIO/OmegaDockGPIO.ino). Installing it replaces the current sketch. Save your project and any EEPROM data first. Only use it if you intend to replace that program. The OS installer and web app do not upload it.

1. In the Arduino IDE, open `OmegaDockGPIO.ino`, choose **Arduino Uno** (ATmega328P, 16 MHz) and compile it. To program the Dock, follow the [Arduino Dock 2 programming instructions](peripherals.md#arduino-dock-2). ISP can erase the bootloader.
2. Keep UART1 selected, close the serial monitor and open **Arduino Dock → Arduino pins**. The helper listens at 57600 baud for the sketch's ready line. It sends no command if that line is missing.
3. Choose D2–D13 or A0–A3. Read a digital level, select input or input pull-up, or set a known compatible output. A0–A3 also provide 10-bit ADC readings. D3, D5, D6, D9, D10 and D11 accept PWM values from 0 to 255. D0/D1 and A4/A5 stay dedicated to UART and I²C.

```sh
omega arduino gpio read D2
omega arduino gpio analog A0
omega arduino gpio pwm D3 128
omega arduino gpio input D3
```

Use the [schematics](https://github.com/OnionIoT/Onion-Hardware/tree/9d0aa888e28d08765773372775a8133c585c7656/Schematics) for physical routing. The ATmega side uses 5 V logic. Keep the onboard level shifter between the ATmega and the Omega. Outputs stay active until the sketch changes them or the MCU resets. See the [validation record](board-results.md) for the hardware actually tested.
