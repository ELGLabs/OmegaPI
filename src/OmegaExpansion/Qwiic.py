# SPDX-License-Identifier: AGPL-3.0-only
"""Read specific Qwiic modules on bus 0, without scanning unrelated addresses."""

import struct
import time

from .AdcExp import _Bus


def signed12(n):
    return (n & 0x7FF) - (n & 0x800)


def grid(address=0x69, bus=None):
    """Return 64 AMG8833 pixels in native register order, in Celsius."""
    if address not in (0x68, 0x69):
        raise ValueError("AMG8833 uses address 0x68 or 0x69")
    if bus is None:
        bus = _Bus()
    raw = bytearray()
    for start in range(0x80, 0x100, 16):
        row = bus.readBytes(address, start, 16)
        if len(row) != 16:
            raise OSError("Incomplete thermal image")
        raw.extend(row)
    return [signed12(pixel) / 4 for pixel in struct.unpack("<64H", raw)]


def compensate(raw, trim, humidity):
    """Apply the BME280 compensation equations from Bosch BST-BME280-DS001."""
    pressure = int.from_bytes(raw[:3], "big") >> 4
    temperature = int.from_bytes(raw[3:6], "big") >> 4
    rh = int.from_bytes(raw[6:], "big")
    if len(raw) != 8 or 0x80000 in (pressure, temperature) or rh == 0x8000:
        raise ValueError("No sensor reading")
    t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9 = struct.unpack_from("<HhhH8h", trim)
    if not p1 or not t1 or not t2:
        raise ValueError("Missing sensor calibration")
    delta = (temperature - t1 * 16) / 2**14
    fine = delta * t2 + (delta / 8) ** 2 * t3
    celsius = fine / 5120
    offset = int(fine) / 2 - 64000
    baseline = p6 * offset**2 / 2**17 + p5 * offset / 2 + p4 * 65536
    gain = p1 * (1 + (p3 * offset**2 / 2**19 + p2 * offset) / 2**34)
    if not gain:
        raise ValueError("Invalid pressure calibration")
    pa = ((1 << 20) - pressure - baseline / 4096) * 6250 / gain
    pa += (p9 * pa**2 / 2**31 + p8 * pa / 2**15 + p7) / 16
    h1 = trim[25]
    h2, h3, a, b, c, h6 = struct.unpack("<hBBBBb", humidity)
    h4, h5 = signed12(a * 16 + (b & 15)), signed12(c * 16 + (b >> 4))
    shift = int(fine) - 76800
    relative = (rh - h4 * 64 - h5 * shift / 2**14) * h2 / 65536
    relative *= 1 + h6 * shift / 2**26 * (1 + h3 * shift / 2**26)
    relative *= 1 - h1 * relative / 2**19
    return {
        "celsius": round(celsius, 2),
        "hPa": round(pa / 100, 2),
        "humidity": round(max(0, min(100, relative)), 2),
    }


def environmental(address=0x77, bus=None):
    """Read a BME280 in normal mode or trigger one sample in sleep mode."""
    if address not in (0x76, 0x77):
        raise ValueError("BME280 uses address 0x76 or 0x77")
    if bus is None:
        bus = _Bus()

    def read(reg, length=1):
        data = bytes(bus.readBytes(address, reg, length))
        if len(data) != length:
            raise OSError("Incomplete BME280 measurement")
        return data

    def write(reg, data):
        if bus.writeBytes(address, reg, [data]):
            raise OSError("BME280 sampling failed")

    if read(0xD0)[0] != 0x60:
        raise ValueError("Expected a Bosch BME280")
    if read(0xF3)[0] & 1:
        raise ValueError("BME280 is loading calibration")
    trim, humidity = read(0x88, 26), read(0xE1, 7)
    control = read(0xF4)[0]
    if control & 3 == 3:
        return compensate(read(0xF7, 8), trim, humidity)
    if control & 3:
        raise ValueError("BME280 is busy")
    previous = read(0xF2)[0]
    try:
        write(0xF2, 1)
        write(0xF4, 0x25)
        time.sleep(0.018)
        if read(0xF3)[0] & 8:
            raise OSError("BME280 did not finish sampling")
        return compensate(read(0xF7, 8), trim, humidity)
    finally:
        write(0xF2, previous)
        write(0xF4, control)
