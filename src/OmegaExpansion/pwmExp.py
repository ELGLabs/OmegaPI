# SPDX-License-Identifier: AGPL-3.0-only
"""Sixteen-channel Onion PWM Expansion. All channels share one frequency."""

from ctypes import c_float
from ._exp import call, integer, setVerbosity as setVerbosity


def number(value, low, high):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"Expected a number in {low}..{high}")
    return c_float(value)


def driverInit():
    return call("pwmexp", "pwmDriverInit")


def checkInit():
    return call("pwmexp", "pwmCheckInit", output=True)


def disableChip():
    return call("pwmexp", "pwmDisableChip")


def setFrequency(frequency):
    return call("pwmexp", "pwmSetFrequency", number(frequency, 24, 1526))


def setupDriver(channel, duty, delay=0):
    return call(
        "pwmexp",
        "pwmSetupDriver",
        integer(channel, -1, 15),
        number(duty, 0, 100),
        number(delay, 0, 100),
    )
