# SPDX-License-Identifier: GPL-2.0-only
"""Onion I2C operations on Linux i2c-dev. No bus activity at import time."""

import ctypes as c
import fcntl
import os

import omega_docks

I2C_SLAVE = 0x0703
I2C_RDWR = 0x0707
I2C_M_RD = 1


class Message(c.Structure):
    _fields_ = [
        ("addr", c.c_uint16),
        ("flags", c.c_uint16),
        ("len", c.c_uint16),
        ("buf", c.c_void_p),
    ]


class Transfer(c.Structure):
    _fields_ = [("msgs", c.POINTER(Message)), ("nmsgs", c.c_uint32)]


def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"Expected integer from {lo} to {hi}")
    return value


class OnionI2C:
    def __init__(self, adapter=0):
        self.path = f"/dev/i2c-{integer(adapter, 0, 255)}"

    def _transfer(self, dev, outgoing, count):
        integer(dev, 0x08, 0x77)
        integer(len(outgoing), 1, 8192)
        tx = c.create_string_buffer(outgoing, len(outgoing))
        rx = c.create_string_buffer(count)
        messages = (Message * 2)(
            Message(dev, 0, len(outgoing), c.addressof(tx)),
            Message(dev, I2C_M_RD, count, c.addressof(rx)),
        )
        request = Transfer(messages, 2 if count else 1)
        fd = os.open(self.path, os.O_RDWR)
        try:
            if self.path == "/dev/i2c-0":
                omega_docks.require_bus("i2c", "i2c")
            # Check for an attached kernel client. Do not use I2C_SLAVE_FORCE.
            fcntl.ioctl(fd, I2C_SLAVE, dev)
            if fcntl.ioctl(fd, I2C_RDWR, request) != request.nmsgs:
                raise OSError("Incomplete I2C transaction")
            return list(rx.raw)
        finally:
            os.close(fd)

    def readBytes(self, devAddr, addr, size):
        return self._transfer(
            devAddr, bytes([integer(addr, 0, 255)]), integer(size, 1, 8192)
        )

    def writeByte(self, devAddr, addr, value):
        return self.writeBytes(devAddr, addr, [value])

    def writeBytes(self, devAddr, addr, values):
        return self.write(devAddr, [addr, *values])

    def write(self, devAddr, values):
        try:
            self._transfer(devAddr, bytes(integer(v, 0, 255) for v in values), 0)
            return 0
        except (OSError, ValueError, TypeError, RuntimeError):
            return 1
