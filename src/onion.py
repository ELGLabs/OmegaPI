#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Onion command spellings on OmegaPI. Never emulate OpenWrt firmware writes."""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zoneinfo import available_timezones

OMEGA = "/usr/local/sbin/omega"
VERSION = "0.4.0"


def device():
    return {
        "hostname": platform.node(),
        "system": "Debian " + Path("/etc/debian_version").read_text().strip(),
        "kernel": platform.release(),
        "omegapi": VERSION,
    }


def configure_zone(zone):
    if zone not in available_timezones() or not re.fullmatch(r"[A-Za-z0-9_+/-]+", zone):
        raise ValueError("Choose a zone listed by onion time list")
    with tempfile.TemporaryDirectory(dir="/etc") as temp:
        link = Path(temp) / "localtime"
        link.symlink_to(Path("/usr/share/zoneinfo") / zone)
        label = Path(temp) / "timezone"
        label.write_text(zone + "\n")
        label.chmod(0o644)
        os.replace(link, "/etc/localtime")
        os.replace(label, "/etc/timezone")


def pwm(values):
    if len(values) not in (2, 3) or values[0] not in ("0", "2", "3"):
        raise ValueError("Use channel 0, 2 or 3. GPIO19 is reserved for the Dock.")
    if len(values) == 2 and values[1] == "disable":
        return ["pwm", "off", "--channel", values[0]]
    if len(values) != 3:
        raise ValueError("Expected CHANNEL DUTY FREQUENCY")
    return ["pwm", "set", values[2], values[1], "--channel", values[0]]


def main(argv):
    prog = Path(sys.argv[0]).name
    if prog in ("oupgrade", "onion-console"):
        if argv in (["-v"], ["--version"], ["version"]) or (
            not argv and prog == "onion-console"
        ):
            print(json.dumps(device(), indent=2))
            return 0
        if prog == "onion-console" and argv in (
            ["start"],
            ["stop"],
            ["status"],
            ["restart"],
            ["fingerprint"],
        ):
            return subprocess.call(["/usr/local/sbin/omega-web", *argv])
        print(
            "Use OmegaPI releases for Debian. OpenWrt upgrades are not supported.",
            file=sys.stderr,
        )
        return 0 if argv in (["-h"], ["--help"]) else 2
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument(
        "-j", action="store_true", help="JSON output for OS, time and Ethernet queries"
    )
    p.add_argument("-v", "--version", action="version", version="OmegaPI " + VERSION)
    sub = p.add_subparsers(dest="topic", required=True)
    sub.add_parser("os").add_argument("action", choices=["version", "update"])
    sub.add_parser("ethernet").add_argument("action", choices=["check"])
    sub.add_parser("pwm").add_argument(
        "params", nargs="+", metavar="CHANNEL DUTY HZ | CHANNEL disable"
    )
    zone = sub.add_parser("time")
    zone.add_argument("action", choices=("list", "get", "set"))
    zone.add_argument("zone", nargs="?")
    zone.add_argument(
        "posix",
        nargs="?",
        help="Compatibility only. Debian reads its IANA zone database.",
    )
    for name in ("status", "gpio", "wifi", "led", "arduino"):
        sub.add_parser(name, add_help=False).add_argument(
            "params", nargs=argparse.REMAINDER
        )
    args = p.parse_args(argv)
    if args.topic == "os":
        if args.action != "version":
            raise ValueError("Use matched OmegaPI releases. No firmware was written.")
        result = device()
    elif args.topic == "time":
        if args.action == "list":
            zones = sorted(available_timezones())
            print(json.dumps(zones) if args.j else "\n".join(zones))
            return 0
        if args.action == "set":
            configure_zone(args.zone)
        result = {"timezone": Path("/etc/timezone").read_text().strip()}
    elif args.topic == "ethernet":
        data = json.loads(
            subprocess.check_output(["ip", "-j", "addr", "show", "dev", "lan0"])
        )
        result = {
            "interface": "lan0",
            "link": data[0]["operstate"],
            "addresses": [a["local"] for a in data[0]["addr_info"]],
        }
    else:
        command = (
            pwm(args.params) if args.topic == "pwm" else [args.topic, *args.params]
        )
        return subprocess.call([OMEGA, *command])
    print(
        json.dumps(result)
        if args.j
        else "\n".join(f"{k} {v}" for k, v in result.items())
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"onion: {exc}")
