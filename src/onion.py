#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Onion command spellings on OmegaPI. Never emulate OpenWrt firmware writes."""

import argparse
import json
import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import available_timezones

import omega_docks

OMEGA = "/usr/local/sbin/omega"
VERSION = "0.6.0"
ETC = Path("/etc")
MDNS = Path("/usr/local/sbin/omega-mdns")
RELEASES = "https://api.github.com/repos/ELGLabs/OmegaPI/releases/latest"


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


def configure_hostname(name):
    if not isinstance(name, str) or not re.fullmatch(
        r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", name
    ):
        raise ValueError("Use 1–63 letters, digits or internal hyphens.")
    previous = socket.gethostname()
    hosts = ETC / "hosts"
    hostname = ETC / "hostname"
    if hosts.is_symlink() or hostname.is_symlink():
        raise ValueError("Expected regular Debian hostname files")
    lines = hosts.read_text().splitlines()
    found = False
    for i, line in enumerate(lines):
        if line.split()[:1] == ["127.0.1.1"]:
            fields, mark, comment = line.partition("#")
            aliases = [v for v in fields.split()[2:] if v not in (name, previous)]
            lines[i] = " ".join(["127.0.1.1", name, *aliases]) + (
                " #" + comment if mark else ""
            )
            found = True
    if not found:
        lines.append("127.0.1.1 " + name)
    with tempfile.TemporaryDirectory(dir=ETC) as td:
        stage = Path(td)
        for dest, body in ((hostname, name + "\n"), (hosts, "\n".join(lines) + "\n")):
            tmp = stage / dest.name
            tmp.write_text(body)
            tmp.chmod(0o644)
        original = stage / "original"
        original.write_bytes(hostname.read_bytes())
        original.chmod(0o644)
        socket.sethostname(name.encode("ascii"))
        try:
            os.replace(stage / "hostname", hostname)
            os.replace(stage / "hosts", hosts)
        except OSError:
            socket.sethostname(previous.encode("ascii"))
            os.replace(original, hostname)
            raise
    if MDNS.exists() and Path("/run/omegapi/ap").exists():
        if subprocess.run([str(MDNS), "restart"], timeout=12).returncode:
            print("Hostname saved. Local name discovery unavailable.", file=sys.stderr)
    return name


def release_info():
    """Compare the public release version. Never start an installation."""
    req = urllib.request.Request(
        RELEASES,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "OmegaPI/" + VERSION,
        },
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        body = response.read(262145)
    if len(body) > 262144:
        raise ValueError("Release metadata too large")
    data = json.loads(body)
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or not re.fullmatch(r"v\d{1,5}\.\d{1,5}\.\d{1,5}", tag):
        raise ValueError("Unexpected OmegaPI release version")
    latest = tuple(map(int, tag[1:].split(".")))
    return {
        "installed": VERSION,
        "available": tag[1:],
        "update": latest > tuple(map(int, VERSION.split("."))),
        "url": "https://github.com/ELGLabs/OmegaPI/releases/tag/" + tag,
    }


def clock_status(refresh=False, *, sync=False):
    """Only contact the local Debian client. Keep UTC and local offsets explicit."""
    available = (ETC / "chrony/conf.d/omegapi.conf").is_file()
    enabled = available and any((ETC / "rc2.d").glob("S*chrony"))
    cli = ["/usr/bin/chronyc", "-n", "-h", "/run/chrony/chronyd.sock"]
    running = synced = False
    if available:
        try:
            if sync and not enabled:
                raise ValueError("Enable the time client before requesting a sync")
            if refresh or sync:
                subprocess.run(
                    [*cli, "refresh"], capture_output=True, check=True, timeout=6
                )
            if sync:
                # Request fresh measurements. chronyd decides whether to step
                # or slew according to its existing configuration.
                for command in (["online"], ["burst", "2/4"]):
                    subprocess.run(
                        [*cli, *command], capture_output=True, check=True, timeout=5
                    )
                subprocess.run(
                    [*cli, "waitsync", "5", "0", "0", "1"],
                    capture_output=True,
                    check=False,
                    timeout=8,
                )
            result = subprocess.run(
                [*cli, "-c", "tracking"], capture_output=True, text=True, timeout=5
            )
            fields = result.stdout.strip().split(",")
            running = result.returncode == 0 and len(fields) >= 13
            synced = running and fields[-1] in (
                "Normal",
                "Insert second",
                "Delete second",
            )
        except (OSError, subprocess.SubprocessError):
            if refresh or sync:
                raise ValueError("Time service unavailable") from None
    if (refresh or sync) and not running:
        raise ValueError("Use the full image with the time client enabled")
    return {
        "timezone": (ETC / "timezone").read_text().strip(),
        "local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "available": available,
        "enabled": enabled,
        "running": running,
        "synchronized": synced,
    }


def pwm(values):
    if len(values) not in (2, 3) or values[0] not in ("0", "1", "2", "3"):
        raise ValueError("Choose PWM channel 0, 1, 2 or 3")
    if (
        values[0] == "1"
        and 19 in omega_docks.reserved(omega_docks.selected())
        and omega_docks.current("uart1") != "pwm01"
    ):
        raise ValueError("Use channel 0, 2 or 3. GPIO19 is reserved for the Dock.")
    if len(values) == 2 and values[1] == "disable":
        return ["pwm", "off", "--channel", values[0]]
    if len(values) != 3:
        raise ValueError("Expected CHANNEL DUTY FREQUENCY")
    return ["pwm", "set", values[2], values[1], "--channel", values[0]]


def main(argv):
    prog = Path(sys.argv[0]).name
    if prog in ("oupgrade", "onion-console"):
        if (
            prog == "oupgrade"
            and argv
            and all(v in ("-c", "-check", "--check", "-u", "--ubus") for v in argv)
            and any(v in ("-c", "-check", "--check") for v in argv)
        ):
            print(json.dumps(release_info()))
            return 0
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
        if argv in (["-h"], ["--help"]):
            if prog == "oupgrade":
                print(
                    "oupgrade -v | -c [--ubus]  Show version or check OmegaPI releases. No flash writes."
                )
            else:
                print(
                    "onion-console start | stop | restart | status | fingerprint | version"
                )
            return 0
        print(
            "Use OmegaPI releases for Debian. OpenWrt upgrades are not supported.",
            file=sys.stderr,
        )
        return 2
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("-t", action="store_true", help="Use temporary Ethernet settings")
    p.add_argument(
        "-j",
        "--json",
        "-json",
        dest="j",
        action="store_true",
        help="JSON output for OS, time and Ethernet queries",
    )
    p.add_argument("-v", "--version", action="version", version="OmegaPI " + VERSION)
    sub = p.add_subparsers(dest="topic", required=True)
    sub.add_parser("os").add_argument("action", choices=["version", "check", "update"])
    host = sub.add_parser("hostname")
    host.add_argument("action", choices=("get", "set"))
    host.add_argument("name", nargs="?")
    sub.add_parser("ethernet").add_argument(
        "action", choices=("check", "client", "host", "router", "bridge", "off")
    )
    sub.add_parser("pwm").add_argument(
        "params", nargs="+", metavar="CHANNEL DUTY HZ | CHANNEL disable"
    )
    zone = sub.add_parser("time")
    zone.add_argument(
        "action", choices=("list", "get", "set", "status", "refresh", "sync")
    )
    zone.add_argument("zone", nargs="?")
    zone.add_argument(
        "posix",
        nargs="?",
        help="Compatibility only. Debian reads its IANA zone database.",
    )
    for name in ("status", "gpio", "wifi", "led", "arduino", "w1", "mux", "dock"):
        sub.add_parser(name, add_help=False).add_argument(
            "params", nargs=argparse.REMAINDER
        )
    args = p.parse_args(argv)
    if args.t and args.topic != "ethernet":
        raise ValueError("Use -t with ethernet")
    if args.topic == "os":
        if args.action == "update":
            raise ValueError("Use matched OmegaPI releases. No firmware was written.")
        result = device() if args.action == "version" else release_info()
    elif args.topic == "hostname":
        result = {
            "hostname": configure_hostname(args.name)
            if args.action == "set"
            else socket.gethostname()
        }
    elif args.topic == "time":
        if args.action != "set" and args.zone is not None:
            raise ValueError("Only time set accepts a time zone")
        if args.action == "set" and not args.zone:
            raise ValueError("Choose a zone from onion time list")
        if args.action == "list":
            zones = sorted(available_timezones())
            print(json.dumps(zones) if args.j else "\n".join(zones))
            return 0
        if args.action == "set":
            configure_zone(args.zone)
        if args.action in ("status", "refresh", "sync"):
            result = clock_status(
                refresh=args.action == "refresh", sync=args.action == "sync"
            )
        else:
            result = {"timezone": (ETC / "timezone").read_text().strip()}
    elif args.topic == "ethernet":
        command = [OMEGA, "ethernet", args.action]
        if not args.t and args.action != "check":
            command.append("--remember")
        if args.j:
            command.append("--json")
        return subprocess.call(command)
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
    if args.topic == "time" and args.action == "sync" and not result["synchronized"]:
        print(
            "No synchronized time source yet. Check the router and run onion time status.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"onion: {exc}")
