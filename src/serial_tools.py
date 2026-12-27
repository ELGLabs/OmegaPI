#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read one GPS fix or a bounded sample from an explicitly selected serial port."""

import argparse
import json
import re
import subprocess
import sys
import time
from functools import reduce
from operator import xor

import omega_docks

PORTS = {"dock": "/dev/ttyS1", "uart2": "/dev/ttyS2", "gps": "/dev/ttyACM0"}
BAUD = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400)


def coordinate(text, direction, negative, limit):
    width = 4 if limit == 90 else 5
    if not re.fullmatch(rf"[0-9]{{{width}}}(?:\.[0-9]+)?", text):
        raise ValueError("Invalid GPS coordinate")
    degrees, minutes = divmod(float(text), 100)
    if minutes >= 60 or degrees + minutes / 60 > limit:
        raise ValueError("GPS fix out of range")
    return round((degrees + minutes / 60) * (-1 if direction == negative else 1), 7)


def parse_nmea(raw):
    """Decode checksum-verified RMC or GGA, including multi-GNSS talker IDs."""
    m = re.fullmatch(rb"\$([ -~]{1,100})\*([0-9a-fA-F]{2})", raw.strip())
    if not m or reduce(xor, m[1], 0) != int(m[2], 16):
        return None
    fields = m[1].decode("ascii").split(",")
    if not re.fullmatch(r"[A-Z]{2}(RMC|GGA)", fields[0]) or len(fields) < 10:
        return None
    rmc = fields[0].endswith("RMC")
    if (rmc and fields[2] != "A") or (
        not rmc and fields[6] not in ("1", "2", "3", "4", "5")
    ):
        return {"signal": False}
    start = 3 if rmc else 2
    lat, ns, lon, ew = fields[start : start + 4]
    if ns not in ("N", "S") or ew not in ("E", "W"):
        return None
    try:
        result = {
            "signal": True,
            "latitude": coordinate(lat, ns, "S", 90),
            "longitude": coordinate(lon, ew, "W", 180),
        }
        if rmc:
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", fields[7]):
                result["speed"] = round(float(fields[7]) * 1.852, 3)
            if (
                re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", fields[8])
                and float(fields[8]) < 360
            ):
                result["course"] = float(fields[8])
        if not rmc and fields[7].isdigit():
            result["satellites"] = int(fields[7])
        if (
            not rmc
            and len(fields) > 10
            and fields[10] == "M"
            and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", fields[9])
        ):
            result["altitude"] = float(fields[9])
        if re.fullmatch(r"(?:[01]\d|2[0-3])[0-5]\d[0-5]\d(?:\.\d+)?", fields[1]):
            result["utc"] = fields[1]
        return result
    except ValueError:
        return None


def fix_time(utc):
    whole, _, fraction = utc.partition(".")
    return whole, fraction.rstrip("0")


def read_fix(stream):
    """Combine concurrent GGA and RMC data without mixing different fixes."""
    deadline = time.monotonic() + 4
    sample = None
    kind = None
    while time.monotonic() < deadline:
        line = stream.read_until(b"\n", 128)
        result = parse_nmea(line)
        if result is None:
            continue
        if not result["signal"]:
            sample = None
            continue
        sentence = line.strip()[3:6]
        if sample and sentence != kind and result.get("utc") and sample.get("utc"):
            if fix_time(result["utc"]) == fix_time(sample["utc"]):
                return {**sample, **result}
        if sample is not None:
            return result
        sample, kind = result, sentence
        deadline = min(deadline, time.monotonic() + 1.2)
    return sample or {"signal": False}


def read_sample(port, baud):
    import serial

    device = PORTS[port]
    if port != "gps":
        omega_docks.require_bus("uart1" if port == "dock" else "uart2", "uart")
    if (
        subprocess.run(
            ["fuser", device], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        != 1
    ):
        raise RuntimeError("Serial port is busy or unavailable")
    with serial.Serial(device, baudrate=baud, timeout=0.45, exclusive=True) as stream:
        if port != "gps":
            return {"text": stream.read(4096).decode("utf-8", "replace")}
        return read_fix(stream)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", choices=tuple(PORTS))
    parser.add_argument("--baud", type=int, choices=BAUD, default=9600)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(read_sample(args.port, args.baud), allow_nan=False))
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
