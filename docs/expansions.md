# Onion expansions

Use these commands on the Debian image with the corresponding hardware connected. The examples that initialize devices or change outputs can affect the attached circuit. **Check the board, I²C address and load first.** Running `--help` does not touch the bus.

| Expansion | Interface | Example |
| --- | --- | --- |
| [Relay](https://docs.onion.io/omega2-docs/using-relay-expansion.html) | MCP23008, 0x20–0x27 | `relay-exp read all` |
| [PWM](https://docs.onion.io/omega2-docs/using-pwm-expansion.html) | 16 channels at 0x5a | `pwm-exp -i` initializes the controller with outputs off |
| [OLED](https://docs.onion.io/omega2-docs/using-oled-expansion.html) | 128 × 64 display at 0x3c | `oled-exp -i -c cursor 0,0 write 'OmegaPI'` |
| [ADC](https://docs.onion.io/omega2-docs/using-adc-expansion.html) | ADS1115 at 0x48 or 0x49 | `adc-exp -j -s 0x48 0` |
| [Power Dock 2](https://docs.onion.io/omega2-docs/power-dock-2.html) | Voltage readout at 0x4d | `power-dock2 -j` |
| [GPS](https://docs.onion.io/omega2-docs/using-gps-expansion.html) | USB serial at `/dev/ttyACM0` | `ubus call gps info` or `omega-serial gps` |

Use `relay-exp -s 000` for the default address 0x27, or `-a 0x23` for an explicit address. The Python API accepts an offset from 0 to 7. Use `-i` to initialize the chip before driving a relay. Initialization turns both relays off.

All PWM Expansion outputs share the frequency set by `-f`. Use `-p` for pulse and period in milliseconds, or `-s` to put the expansion to sleep. Built-in PWM pins use the separate `omega pwm` command.

Select [the correct Power Dock](docks.md#power-dock) before lighting the battery LEDs. Use `power-dock -l` on the original Power Dock. The newer `power-dock2 -j` reads voltage only. Add `--indicator` to light its LEDs. GPIO16 and GPIO19 have other roles on Arduino Dock 2.

## Onion expansion commands on the development branch

The local `i2c_exp` service accepts the [Onion expansion JSON format](https://github.com/OnionIoT/i2c-exp-driver/tree/0379a6ee3c7fe8ce54e8bf161e8ec7a448fc3572). Run `ubus -v list i2c_exp` to list the methods. `ubus call i2c_exp status` checks the adapter without touching I²C. Only run the examples for hardware you actually connected, with the pins in I²C mode.

Read channel 0 on a Relay Expansion with all three switches at zero.

```sh
ubus call i2c_exp relay-exp '{"command":"get","params":{"channel":0,"address":"000"}}'
```

The relay also accepts a hex address such as `0x27`. A `set` request takes a `state` of `on` or `off`. The PWM Expansion accepts `init`, `sleep`, `set` and `set-period`. Frequency is shared by all channels. The OLED accepts `i` to initialize and `c` to clear. This example changes the attached display.

```sh
ubus call i2c_exp oled-exp '{"command":"set","option":"ic","params":{"write":"Hello Omega"}}'
```

## Additional apps

On the development branch, the GPS app and `omega-serial gps` combine matching RMC and GGA samples for a single UTC fix. Available fields include altitude in metres, satellite count, speed in km/h and course in degrees. `ubus call gps info` provides the [Onion ogps](https://github.com/OnionIoT/ogps/tree/9f93b8269519d81f5f874574b5329909cac0315c) string fields and reports missing measurements as empty strings. No GPS daemon runs in the background.

- **Sensor Monitor** plots A0–A3 on the ADC Expansion. Choose the switch address, then select **Start monitoring**. The browser keeps up to 30 samples for CSV export. `adc-exp -j all` reads the four inputs in sequence.
- **SparkFun Qwiic** supports [BME280](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf) temperature, humidity and pressure at 0x76 or 0x77 and the [AMG8833](https://cdn.sparkfun.com/assets/4/1/c/0/1/Grid-EYE_Datasheet.pdf) 8 × 8 temperature grid at 0x68 or 0x69. Check the attached device first. These addresses can also belong to other peripherals. The BME280 may be woken briefly for a reading. Use `qwiic-exp bme280 --address 0x77` or `qwiic-exp amg8833 --address 0x69`. Other modules in the [original catalog](https://github.com/OnionIoT/OOS-App-Sparkfun-Qwiic/tree/1c9d1b919d4bb19c811b77a97954db0a97f7a850) have no controls in this build.
- **Webcam** requires an MJPEG-capable USB camera at `/dev/video0`. `omega-camera >frame.jpg` saves one frame. Time-lapse saves 2–120 numbered JPEGs in a new workspace folder with 2–3600 seconds between frames. A new capture waits for the previous one. Switching apps stops future captures.
- **Serial monitor** reads a sample from a free UART. `omega-serial dock --baud 115200` reads UART1. `omega-serial uart2 --baud 9600` requires the UART2 mux to be in UART mode. A read consumes data. Do not run a second reader.
- **1-Wire** lists registered DS18B20 sensors in `/sys/bus/w1/devices/`. The new kernel supports attaching a GPIO master at runtime. Older kernels can still read sensors connected to an existing master.

### USB camera settings on the development branch

Use the [Onion command names](https://github.com/OnionIoT/Onion-Scripts/blob/924e9240fa9aa873bf2e10cd2e679c2d42c25955/onion.sh) to set defaults for local V4L2 snapshots. No command here starts an HTTP stream or changes the web login. `setup` resets the preferences to 640×480 and 15 fps.

```sh
onion mjpg-streamer status
onion mjpg-streamer resolution 320x240
onion mjpg-streamer fps 10
omega-camera > frame.jpg
```

Choose 320×240, 640×480, 800×600 or 1280×720. For a single photo, use `omega-camera --resolution 640x480 > photo.jpg`. A camera may choose a nearby supported size or rate. The 1–30 fps setting requests a device capture rate. The browser still downloads one frame at a time and limits each JPEG to 1 MiB.

## Set up a 1-Wire bus

The [original example](https://docs.onion.io/omega2-docs/communicating-with-1w-devices.html) uses GPIO19. **On Arduino Dock 2 that pin resets the ATmega328P.** Choose one free GPIO from 0–3, 14, 35–37. With power off, connect an externally powered 3.3 V DS18B20, a common ground and the sensor’s specified pull-up to 3.3 V. The example below assumes the data wire is on GPIO14.

1. In **1-Wire**, select pin **14** and choose **Attach bus**. Confirm only after checking the circuit.
2. Wait a few seconds. Select **Refresh devices**, then **Read temperature**.
3. Select **Release bus** before using that GPIO elsewhere. No pin is reserved at the next boot.

From a terminal, run these commands on a free GPIO.

```sh
omega w1 attach 14
omega w1 status
ls /sys/bus/w1/devices/
cat /sys/bus/w1/devices/28-*/w1_slave
omega w1 off
```

If the selector is absent, the running kernel lacks the OmegaPI selector. Installing only the console cannot replace the kernel.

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
