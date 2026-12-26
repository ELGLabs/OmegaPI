# SPDX-License-Identifier: AGPL-3.0-only
"""Lazy Python bindings to the separately installed expansion libraries."""

import ctypes as c
from functools import lru_cache


def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"Expected an integer in {lo}..{hi}")
    return value


@lru_cache(maxsize=4)
def library(name):
    return c.CDLL("/usr/lib/libonion" + name + ".so", use_errno=True)


def call(lib, function, *args, output=False):
    fn = getattr(library(lib), function)
    result = c.c_int()
    if output:
        args = (*args, c.byref(result))
    if fn(*args):
        raise OSError("Expansion operation failed. Check the selected I2C device.")
    return result.value


def setVerbosity(level):
    fn = library("debug").onionSetVerbosity
    fn.restype = None
    fn(integer(level, -1, 2))
    return 0
