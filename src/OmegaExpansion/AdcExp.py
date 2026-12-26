# SPDX-License-Identifier: AGPL-3.0-only
"""ADS1115 on the Onion ADC Expansion. Samples are signed and MSB first."""

import time
from ._exp import integer, library
from ctypes import c_uint8


class _Bus:
    def writeBytes(self, address, register, values):
        buf = (c_uint8 * len(values))(*values)
        return library("i2c").i2c_writeBuffer(0, address, register, buf, len(buf))

    def readBytes(self, address, register, size):
        buf = (c_uint8 * size)()
        if library("i2c").i2c_read(0, address, register, buf, size):
            raise OSError("I2C conversion read failed")
        return list(buf)


class AdcExp:
    gains = (2 / 3, 1, 2, 4, 8, 16)
    ranges = (6.144, 4.096, 2.048, 1.024, 0.512, 0.256)
    rates = (8, 16, 32, 64, 128, 250, 475, 860)

    def __init__(self, address=0x48, i2c=None):
        self.bus = _Bus() if i2c is None else i2c
        self.address = integer(address, 0x48, 0x49)
        self.gain = 1

    def _write(self, register, value):
        if self.bus.writeBytes(
            self.address, register, [(value >> 8) & 255, value & 255]
        ):
            raise OSError("ADC configuration failed")

    def get_last_result(self):
        result = self.bus.readBytes(self.address, 0, 2)
        if len(result) != 2:
            raise OSError("Incomplete ADC conversion")
        return int.from_bytes(bytes(result), "big", signed=True)

    def get_last_voltage(self):
        return self._volts(self.get_last_result(), self.gain)

    def _volts(self, sample, gain):
        return sample * self.ranges[self.gains.index(gain)] / 32768

    def _start(self, mux, gain, rate, single, comparator=None):
        if rate is None:
            rate = 128
        if rate not in self.rates or gain not in self.gains:
            raise ValueError("Unsupported ADS1115 data rate or gain")
        config = 0x8000 | (mux << 12) | (self.gains.index(gain) << 9)
        config |= (int(single) << 8) | (self.rates.index(rate) << 5)
        if comparator is None:
            config |= 3
        else:
            high, low, active_low, traditional, latch, count = comparator
            integer(high, -32768, 32767)
            integer(low, -32768, high)
            config |= (not traditional) << 4 | (not active_low) << 3
            config |= bool(latch) << 2 | (1, 2, 4).index(count)
            self._write(3, high)
            self._write(2, low)
        self._write(1, config)
        self.gain = gain
        time.sleep(1.2 / rate + 0.001)
        return self.get_last_result()

    def read_adc(self, channel, gain=1, data_rate=None):
        return self._start(4 + integer(channel, 0, 3), gain, data_rate, True)

    def read_voltage(self, channel, gain=2 / 3, data_rate=None):
        return self._volts(self.read_adc(channel, gain, data_rate), gain)

    def read_adc_difference(self, differential, gain=1, data_rate=None):
        return self._start(integer(differential, 0, 3), gain, data_rate, True)

    def start_adc(self, channel, gain=1, data_rate=None):
        return self._start(4 + integer(channel, 0, 3), gain, data_rate, False)

    def start_adc_difference(self, differential, gain=1, data_rate=None):
        return self._start(integer(differential, 0, 3), gain, data_rate, False)

    def start_adc_comparator(
        self,
        channel,
        high_threshold,
        low_threshold,
        gain=1,
        data_rate=None,
        active_low=True,
        traditional=True,
        latching=False,
        num_readings=1,
    ):
        return self._start(
            4 + integer(channel, 0, 3),
            gain,
            data_rate,
            False,
            (
                high_threshold,
                low_threshold,
                active_low,
                traditional,
                latching,
                num_readings,
            ),
        )

    def start_adc_difference_comparator(
        self,
        differential,
        high_threshold,
        low_threshold,
        gain=1,
        data_rate=None,
        active_low=True,
        traditional=True,
        latching=False,
        num_readings=1,
    ):
        return self._start(
            integer(differential, 0, 3),
            gain,
            data_rate,
            False,
            (
                high_threshold,
                low_threshold,
                active_low,
                traditional,
                latching,
                num_readings,
            ),
        )

    def stop_adc(self):
        self._write(1, 0x0183)
