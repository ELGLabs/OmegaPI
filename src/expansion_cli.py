#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Onion expansion commands for the Debian port. No implicit device probes."""

import argparse
import fcntl
import json
import math
import re
import sys
import time

import omega_docks
from pathlib import Path

from OmegaExpansion import AdcExp, oledExp, pwmExp, relayExp, Qwiic
from OmegaExpansion.AdcExp import _Bus


def bit(value):
    data = {"on": 1, "off": 0, "1": 1, "0": 0}
    if value not in data:
        raise ValueError("Expected on, off, 1 or 0")
    return data[value]


def relay_plan(opt):
    if opt.switch is not None:
        if not re.fullmatch("[01]{3}", opt.switch):
            raise ValueError("Use three switch positions, e.g. 000")
        address = 7 - int(opt.switch, 2)
    else:
        address = int(opt.address, 16) - 0x20
    if not 0 <= address <= 7:
        raise ValueError("Relay address must be 0x20..0x27")
    plan = [(relayExp.driverInit, (address,))] if opt.init else []
    if opt.args:
        if len(opt.args) != 2:
            raise ValueError("Use read CHANNEL or CHANNEL on|off")
        key, value = opt.args
        if key == "read":
            if value not in ("0", "1", "all"):
                raise ValueError("Use channel 0, 1 or all")
            for ch in (0, 1) if value == "all" else (int(value),):
                plan.append((relayExp.readChannel, (address, ch)))
        elif key == "all":
            plan.append((relayExp.setAllChannels, (address, bit(value))))
        elif key in ("0", "1"):
            plan.append((relayExp.setChannel, (address, int(key), bit(value))))
        else:
            raise ValueError("Use channel 0, 1 or all")
    return plan


def pwm_plan(opt):
    if opt.sleep:
        if opt.args or opt.init or opt.freq is not None or opt.period:
            raise ValueError("Use -s alone to put the oscillator to sleep")
        return [(pwmExp.disableChip, ())]
    plan = [(pwmExp.driverInit, ())] if opt.init else []
    frequency = opt.freq
    if opt.args:
        if len(opt.args) not in (2, 3):
            raise ValueError("Use CHANNEL DUTY [DELAY]")
        driver = -1 if opt.args[0] == "all" else int(opt.args[0])
        duty = float(opt.args[1])
        delay = float(opt.args[2]) if len(opt.args) == 3 else 0
        if opt.period:
            if (
                len(opt.args) != 3
                or opt.freq is not None
                or not math.isfinite(delay)
                or delay <= 0
            ):
                raise ValueError("Use -p CHANNEL PULSE_MS PERIOD_MS")
            frequency = 1000 / delay
            duty, delay = 100 * duty / delay, 0
        if not -1 <= driver < 16 or not 0 <= duty <= 100 or not 0 <= delay <= 100:
            raise ValueError("Use channels 0..15 or all and percentages 0..100")
    elif opt.period:
        raise ValueError("Use -p CHANNEL PULSE_MS PERIOD_MS")
    if frequency is not None:
        if not 24 <= frequency <= 1526:
            raise ValueError("Use a frequency from 24 to 1526 Hz")
        plan.append((pwmExp.setFrequency, (frequency,)))
    if opt.args:
        plan.append((pwmExp.setupDriver, (driver, duty, delay)))
    return plan


def oled_plan(opt):
    plan = [(oledExp.driverInit, ())] if opt.init else []
    if opt.clear:
        plan.append((oledExp.clear, ()))
    if len(opt.args) % 2:
        raise ValueError("Each OLED command needs a value")
    toggles = {
        "power": oledExp.setDisplayPower,
        "invert": oledExp.setDisplayMode,
        "dim": oledExp.setDim,
    }
    for op, arg in zip(opt.args[::2], opt.args[1::2]):
        if op in toggles:
            plan.append((toggles[op], (bit(arg),)))
        elif op in ("writeByte", "brightness"):
            n = int(arg, 0)
            if not 0 <= n <= 255:
                raise ValueError("Expected a byte")
            plan.append(
                (
                    oledExp.writeByte if op == "writeByte" else oledExp.setBrightness,
                    (n,),
                )
            )
        elif op in ("cursor", "cursorPixel"):
            row, col = map(int, arg.split(","))
            if not 0 <= row <= 7 or not 0 <= col <= (20 if op == "cursor" else 127):
                raise ValueError("Cursor outside the display")
            plan.append(
                (
                    oledExp.setCursor if op == "cursor" else oledExp.setCursorByPixel,
                    (row, col),
                )
            )
        elif op == "write":
            if any(ch != "\n" and not 32 <= ord(ch) <= 126 for ch in arg):
                raise ValueError("Use printable ASCII for the OLED")
            plan.append((oledExp.write, (arg,)))
        elif op == "draw":
            plan.append((oledExp.drawFromFile, (arg,)))
        elif op == "scroll":
            if arg == "stop":
                plan.append((oledExp.scrollStop, ()))
            elif arg in ("left", "right"):
                plan.append((oledExp.scroll, (int(arg == "right"), 0, 0, 7)))
            elif arg in ("diagonal-left", "diagonal-right"):
                plan.append(
                    (
                        oledExp.scrollDiagonal,
                        (int(arg.endswith("right")), 0, 0, 64, 1, 0, 7),
                    )
                )
            else:
                raise ValueError("Invalid scroll direction")
        else:
            raise ValueError("Unsupported OLED command")
    return plan


def adc_address(value):
    if value.lower() in ("0", "48", "0x48"):
        return 0x48
    if value.lower() in ("1", "49", "0x49"):
        return 0x49
    raise ValueError("Select address 0x48 or 0x49")


def power_voltage():
    raw = _Bus().readBytes(0x4D, 0, 2)
    return (int.from_bytes(bytes(raw), "big") >> 2) * 3.3 * 1.25 / 1024


def parse(prog, argv):
    parser = argparse.ArgumentParser(prog=prog, allow_abbrev=False)
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    if prog in ("relay-exp", "pwm-exp", "oled-exp"):
        parser.add_argument(
            "-i",
            "--init",
            action="store_true",
            help="initialize the selected expansion",
        )
        if prog == "relay-exp":
            group = parser.add_mutually_exclusive_group()
            group.add_argument("-s", "--switch", help="DIP switch bits, e.g. 000")
            group.add_argument(
                "-a", "--address", default="27", help="I2C address 0x20 to 0x27"
            )
            hint = "CHANNEL on|off, all on|off or read CHANNEL"
        elif prog == "pwm-exp":
            parser.add_argument(
                "-f", "--freq", type=float, help="oscillator frequency in Hz"
            )
            parser.add_argument("-p", "--period", action="store_true")
            parser.add_argument("-s", "--sleep", action="store_true")
            hint = "CHANNEL DUTY [DELAY] or -p CHANNEL PULSE_MS PERIOD_MS"
        else:
            parser.add_argument("-c", "--clear", action="store_true")
            hint = "power, invert, dim, brightness, write, writeByte, cursor, cursorPixel, draw or scroll"
        parser.add_argument("args", nargs="*", help=hint)
    elif prog == "adc-exp":
        parser.add_argument("-s", "--switch", default="0x48")
        parser.add_argument("channel", choices=("0", "1", "2", "3", "all"))
    elif prog == "qwiic-exp":
        parser.add_argument("sensor", choices=("amg8833", "bme280"))
        parser.add_argument("--address", type=lambda value: int(value, 0))
    elif prog == "power-dock2":
        parser.add_argument(
            "-l", "--loop", type=int, choices=range(1, 86401), metavar="SECONDS"
        )
        parser.add_argument(
            "--indicator",
            action="store_true",
            help="Also pulse the Power Dock 2 indicator on GPIO16",
        )
        parser.add_argument(
            "-p",
            "--percent",
            action="store_true",
            help="voltage as a percentage of 4.2 V",
        )
    else:
        parser.error(
            "Select relay-exp, pwm-exp, oled-exp, adc-exp, qwiic-exp or power-dock2"
        )
    return parser.parse_args(argv)


def execute(prog, opt):
    omega_docks.require_bus("i2c", "i2c")
    if prog == "qwiic-exp":
        address = opt.address
        if opt.sensor == "amg8833":
            return {"pixels": Qwiic.grid(0x69 if address is None else address)}
        return Qwiic.environmental(0x77 if address is None else address)
    if prog == "adc-exp":
        addr = adc_address(opt.switch)
        if opt.channel == "all":
            sensor = AdcExp.AdcExp(addr)
            return {
                "volts": [round(sensor.read_voltage(i), 4) for i in range(4)],
                "switch": addr - 0x48,
            }
        channel = int(opt.channel)
        return {
            "channel": channel,
            "voltage": round(AdcExp.AdcExp(addr).read_voltage(channel), 4),
            "switch": addr - 0x48,
        }
    if prog == "power-dock2":
        if opt.indicator and omega_docks.selected() != "power-2":
            raise ValueError("Select the matching Power Dock 2 first")
        value = power_voltage()
        if opt.indicator:
            import omegapi_hw

            omegapi_hw.power_indicator("power-2")
        data = {"voltage": round(value, 2)}
        if opt.percent:
            data["percent"] = min(100, int(100 * value / 4.2))
        return data
    plan = {"pwm-exp": pwm_plan, "relay-exp": relay_plan, "oled-exp": oled_plan}[prog](
        opt
    )
    if not plan:
        raise ValueError("No command selected. See --help.")
    result = {}
    if opt.verbose:
        pwmExp.setVerbosity(1)
    for fn, args in plan:
        response = fn(*args)
        if fn is relayExp.readChannel:
            result[f"RELAY{args[1]}"] = "ON" if response else "OFF"
    return result or {"success": True}


def main(prog, argv):
    opt = parse(prog, argv)
    while True:
        report(prog, opt)
        if not getattr(opt, "loop", None):
            return
        sys.stdout.flush()
        time.sleep(opt.loop)


def report(prog, opt):
    # Serialize with GPIO and Dock commands. Never open the bus for --help.
    run = Path("/run/omegapi")
    run.mkdir(mode=0o700, exist_ok=True)
    with (run / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = execute(prog, opt)
    if opt.json or (prog == "qwiic-exp" and not opt.quiet):
        print(json.dumps(result, allow_nan=False))
    elif not opt.quiet:
        if prog == "adc-exp" and opt.channel == "all":
            for ch, value in enumerate(result["volts"]):
                print(f"A{ch} Voltage: {value:.4f} V")
        elif prog == "adc-exp":
            print(f"A{opt.channel} Voltage: {result['voltage']:.2f} V")
        elif prog == "power-dock2":
            print(f"Battery Voltage Level: {result['voltage']:.2f} V")
            if opt.percent:
                print(f"Voltage ratio: {result['percent']}%")
        else:
            for name, value in result.items():
                if name.startswith("RELAY"):
                    print(f"> Reading {name} state: {value}")


if __name__ == "__main__":
    try:
        main(Path(sys.argv[0]).name, sys.argv[1:])
    except (OSError, ValueError, OverflowError) as error:
        sys.exit(f"Expansion: {error}")
