# SPDX-License-Identifier: AGPL-3.0-only
"""Onion 128x64 OLED controls."""

import ctypes as c
import os
from ._exp import call, integer, setVerbosity as setVerbosity


def driverInit():
    return call("oledexp", "oledDriverInit")


def clear():
    return call("oledexp", "oledClear")


def setDisplayPower(on):
    return call("oledexp", "oledSetDisplayPower", integer(on, 0, 1))


def setDisplayMode(invert):
    return call("oledexp", "oledSetDisplayMode", integer(invert, 0, 1))


def setBrightness(level):
    return call("oledexp", "oledSetBrightness", integer(level, 0, 255))


def setDim(dim):
    return call("oledexp", "oledSetDim", integer(dim, 0, 1))


def setMemoryMode(mode):
    return call("oledexp", "oledSetMemoryMode", integer(mode, 0, 2))


def setCursor(row, column):
    return call("oledexp", "oledSetCursor", integer(row, 0, 7), integer(column, 0, 20))


def setCursorByPixel(row, pixel):
    return call(
        "oledexp", "oledSetCursorByPixel", integer(row, 0, 7), integer(pixel, 0, 127)
    )


def setColumnAddressing(startPixel, endPixel):
    return call(
        "oledexp",
        "oledSetColumnAddressing",
        integer(startPixel, 0, 127),
        integer(endPixel, startPixel, 127),
    )


def setTextColumns():
    return call("oledexp", "oledSetTextColumns")


def setImageColumns():
    return call("oledexp", "oledSetImageColumns")


def writeChar(char):
    if not isinstance(char, str) or len(char) != 1 or not 32 <= ord(char) <= 126:
        raise ValueError("Choose one printable ASCII character")
    return call("oledexp", "oledWriteChar", ord(char))


def write(msg):
    if not isinstance(msg, str) or any(
        ch != "\n" and not 32 <= ord(ch) <= 126 for ch in msg
    ):
        raise ValueError("The OLED font supports printable ASCII and line breaks")
    return call("oledexp", "oledWrite", msg.encode("ascii"))


def writeByte(byte):
    return call("oledexp", "oledWriteByte", integer(byte, 0, 255))


def drawFromFile(file):
    raw = os.fsencode(file)
    if b"\0" in raw:
        raise ValueError("Invalid path")
    data = (c.c_uint8 * 1024)()
    call("oledexp", "oledReadLcdFile", raw, data)
    return call("oledexp", "oledDraw", data, 1024)


def scroll(direction, scrollSpeed, startPage, stopPage):
    return call(
        "oledexp",
        "oledScroll",
        integer(direction, 0, 1),
        integer(scrollSpeed, 0, 7),
        integer(startPage, 0, 7),
        integer(stopPage, startPage, 7),
    )


def scrollDiagonal(
    direction, scrollSpeed, fixedRows, scrollRows, verticalOffset, startPage, stopPage
):
    return call(
        "oledexp",
        "oledScrollDiagonal",
        integer(direction, 0, 1),
        integer(scrollSpeed, 0, 7),
        integer(fixedRows, 0, 63),
        integer(scrollRows, 1, 64 - fixedRows),
        integer(verticalOffset, 1, 63),
        integer(startPage, 0, 7),
        integer(stopPage, startPage, 7),
    )


def scrollStop(*args):
    if args and args != (0,):
        raise ValueError("Expected no arguments")
    return call("oledexp", "oledScrollStop")
