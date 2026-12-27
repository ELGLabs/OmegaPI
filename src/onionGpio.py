# SPDX-License-Identifier: GPL-2.0-only
"""Onion GPIO API on Debian. Shares pin selection and ownership with omega."""

import argparse
import fcntl
import os

import omegapi_hw as hw


class OnionGpio:
    def __init__(self, gpioNumber):
        if type(gpioNumber) is not int or gpioNumber not in hw.docks.candidates(
            hw.carrier(), hw.MUX
        ):
            raise ValueError("This GPIO is reserved or unavailable")
        self.gpioNumber = gpioNumber

    def _call(self, op, value=None):
        if os.geteuid():
            raise PermissionError("Run as root")
        args = argparse.Namespace(mode=op, pin=self.gpioNumber, value=value)
        hw.RUN.mkdir(mode=0o700, exist_ok=True)
        with (hw.RUN / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return hw.gpio(args, quiet=True)

    def getDirection(self):
        return {"output": "out", "input": "in"}[self._call("direction")]

    def getValue(self):
        return int(self._call("get"))

    def _change(self, op, value=None):
        if op == "set" and (type(value) is not int or value not in (0, 1)):
            return -1
        try:
            self._call(op, value)
            return 0
        except (OSError, RuntimeError, ValueError):
            return -1

    def setInputDirection(self):
        return self._change("input")

    def setOutputDirection(self, defaultValue=0):
        return self._change("set", defaultValue)

    def setValue(self, value):
        return self._change("set", value)

    def release(self):
        return self._change("release")
