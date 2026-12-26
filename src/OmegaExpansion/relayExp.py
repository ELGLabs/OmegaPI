# SPDX-License-Identifier: AGPL-3.0-only
"""Two-channel Onion Relay Expansion. addr is the offset from 0x20."""

from ._exp import call, integer, setVerbosity as setVerbosity


def driverInit(addr):
    return call("relayexp", "relayDriverInit", integer(addr, 0, 7))


def checkInit(addr):
    return call("relayexp", "relayCheckInit", integer(addr, 0, 7), output=True)


def readChannel(addr, channel):
    return call(
        "relayexp",
        "relayReadChannel",
        integer(addr, 0, 7),
        integer(channel, 0, 1),
        output=True,
    )


def setChannel(addr, channel, state):
    return call(
        "relayexp",
        "relaySetChannel",
        integer(addr, 0, 7),
        integer(channel, 0, 1),
        integer(state, 0, 1),
    )


def setAllChannels(addr, state):
    return call(
        "relayexp", "relaySetAllChannels", integer(addr, 0, 7), integer(state, 0, 1)
    )
