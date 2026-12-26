# Onion expansions

Use these commands on the Debian image with the corresponding hardware connected. The examples that initialize devices or change outputs can affect the attached circuit. **Check the board, I²C address and load first.** Running `--help` does not touch the bus.

| Expansion | Interface | Example |
| --- | --- | --- |
| [Relay](https://docs.onion.io/omega2-docs/using-relay-expansion.html) | MCP23008, 0x20–0x27 | `relay-exp read all` |
| [PWM](https://docs.onion.io/omega2-docs/using-pwm-expansion.html) | 16 channels at 0x5a | `pwm-exp -i` initializes the controller with outputs off |
| [OLED](https://docs.onion.io/omega2-docs/using-oled-expansion.html) | 128 × 64 display at 0x3c | `oled-exp -i -c cursor 0,0 write 'OmegaPI'` |
| [ADC](https://docs.onion.io/omega2-docs/using-adc-expansion.html) | ADS1115 at 0x48 or 0x49 | `adc-exp -j -s 0x48 0` |
| [Power Dock 2](https://docs.onion.io/omega2-docs/power-dock-2.html) | Voltage readout at 0x4d | `power-dock2 -j` |

Use `relay-exp -s 000` for the default address 0x27, or `-a 0x23` for an explicit address. The Python API accepts an offset from 0 to 7. Use `-i` to initialize the chip before driving a relay. Initialization turns both relays off.

All PWM Expansion outputs share the frequency set by `-f`. Use `-p` for pulse and period in milliseconds, or `-s` to put the expansion to sleep. Built-in PWM pins use the separate `omega pwm` command.

The Power Dock 2 readout leaves the battery LEDs alone. GPIO16 and GPIO19 have other roles on the Arduino Dock 2. No Power Dock indicator pulse is generated.

## Python 3

```python
from OmegaExpansion import AdcExp, oledExp, pwmExp, relayExp

# Choose the operation that matches your hardware.
adc = AdcExp.AdcExp(address=0x48)
print(adc.read_voltage(0))
```

The expansion functions follow the [relay](https://docs.onion.io/omega2-docs/relay-expansion-python-module.html), [PWM](https://docs.onion.io/omega2-docs/pwm-expansion-python-module.html) and [OLED](https://docs.onion.io/omega2-docs/oled-expansion-python-module.html) Python APIs. OLED text uses a six-column ASCII font. An LCD image contains 1,024 bytes as pairs of hex digits. Layout and bus errors raise exceptions.

## C

Install the cross-compiled image or extract its headers and libraries into your target sysroot. [Library details and source](../src/expansion/README.md) are in this repository. The simulation tests cover the calling convention, display buffer parsing, invalid parameters and command output. Verify actual output with the corresponding expansion before attaching a load.
