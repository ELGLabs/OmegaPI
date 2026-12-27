"""Run inside the isolated Linux guest on virtual bus adapters only."""

from pathlib import Path
import os

assert os.uname().release == "7.4.0-malta-test"
assert (
    "OmegaPI simulated registers"
    == Path("/sys/bus/i2c/devices/i2c-0/name").read_text().strip()
)
assert Path("/sys/kernel/config/gpio-sim/gpio-device/live").read_text().strip() == "1"

import onionGpio
from OmegaExpansion import onionI2C, onionSpi

pin = onionGpio.OnionGpio(gpio=2, verbose=0)
assert pin.gpio == pin.gpioNumber == 2
assert pin.getActiveLow() == 0
assert not Path("/sys/class/gpio/gpio2").exists()
assert pin.setActiveLow() == 0 and pin.getActiveLow() == 1
assert pin.setOutputDirection(initial=1) == 0 and pin.getValue() == 1
assert pin.setActiveHigh() == 0 and pin.getValue() == 0
assert pin.setOutputDirection(defaultValue=0) == 0
assert pin.setOutputDirection(1) == 0
assert pin.getDirection() == "out" and pin.getValue() == 1
assert pin.setValue(0) == 0 and pin.getValue() == 0
assert pin.setValue(2) == -1
assert pin.setInputDirection() == 0 and pin.getDirection() == "in"
assert pin.release() == 0
assert not Path("/sys/class/gpio/gpio2").exists()

bus = onionI2C.OnionI2C()
assert bus.writeByte(0x2A, 1, 0xAB) == 0
assert bus.writeBytes(0x2A, 2, [0x55, 0x23]) == 0
assert bus.write(0x2A, [4, 0xAF, 0x66]) == 0
assert bus.readBytes(0x2A, 1, 5) == [0xAB, 0x55, 0x23, 0xAF, 0x66]
assert bus.write(0x2B, [0]) == 1
assert bus.write(0, [0]) == 1
assert bus.writeBytes(0x2A, 8, list(range(64))) == 0
assert bus.readBytes(0x2A, 8, 64) == list(range(64))

try:
    onionSpi.SpiDev(0, 0)
    raise AssertionError("CS0 cannot be selected")
except ValueError:
    pass
with onionSpi.SpiDev(0, 1) as target:
    data = [0xF0, 0x01, 0x62]
    assert target.xfer3(data, 2) == [0x55, 0xA4]
    assert target.xfer3(data, 128, 1000000, 2, 8) == [
        data[i % 3] ^ 0xA5 for i in range(128)
    ]
print("PYTHON-BUSES-PASS")
