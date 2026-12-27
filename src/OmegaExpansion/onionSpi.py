# SPDX-License-Identifier: GPL-2.0-only
"""Onion-style half-duplex xfer3 on MT7688 expansion CS1, Linux MIPS o32."""

import ctypes as c
import fcntl
import os

import omega_docks
import platform

from .onionI2C import integer


class Block(c.Structure):
    _fields_ = [
        ("tx", c.c_uint64),
        ("rx", c.c_uint64),
        ("length", c.c_uint32),
        ("speed", c.c_uint32),
        ("delay", c.c_uint16),
        ("bits", c.c_uint8),
        ("reserved", c.c_uint8 * 5),
    ]


class SpiDev:
    def __init__(self, bus=None, device=None):
        self._fd = None
        self.max_speed_hz = 500000
        if bus is not None or device is not None:
            self.open(bus, device)

    def open(self, bus, device):
        integer(bus, 0, 0)
        integer(device, 1, 1)
        if not platform.machine().startswith("mips") or c.sizeof(Block) != 32:
            raise RuntimeError("Requires Linux MIPS spidev")
        if self._fd is not None:
            raise RuntimeError("Already open")
        fd = os.open("/dev/spidev0.1", os.O_RDWR)
        try:
            omega_docks.require_bus("spi_cs1", "spi_cs1")
            # Linux MIPS _IOW('k', 1, __u8), mode 0 on this controller.
            fcntl.ioctl(fd, 0x80016B01, bytearray([0]))
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def xfer3(self, values, readlen, speed_hz=None, delay_usec=0, bits_per_word=8):
        if self._fd is None:
            raise RuntimeError("Open SPI bus 0, chip select 1 first")
        speed = self.max_speed_hz if speed_hz is None else speed_hz
        integer(speed, 100000, 10000000)
        integer(delay_usec, 0, 65535)
        integer(bits_per_word, 8, 8)
        integer(readlen, 1, 4096)
        integer(len(values), 1, 4096)
        tx = c.create_string_buffer(
            bytes(integer(x, 0, 255) for x in values), len(values)
        )
        rx = c.create_string_buffer(readlen)
        # Both transfers are one SPI message, CS1 held between them.
        req = (Block * 2)(
            Block(c.addressof(tx), 0, len(values), speed, delay_usec, 8),
            Block(0, c.addressof(rx), readlen, speed, 0, 8),
        )
        # SPI_IOC_MESSAGE(2) as defined by the MIPS Linux UAPI.
        if fcntl.ioctl(self._fd, 0x80406B00, req) != len(values) + readlen:
            raise OSError("Incomplete SPI transfer")
        return list(rx.raw)
