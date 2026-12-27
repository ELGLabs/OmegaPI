#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""A narrow bridge from documented Omega2 commands to native Debian services."""

import argparse
import contextlib
import fcntl
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
from pathlib import Path

import omega_network


INTERFACES = {
    "network.interface.wlan": "ap0",
    "network.interface.wwan": "wlan0",
    "network.interface.wan": "lan0",
}
AP = "wireless.@wifi-iface[0]"
HOST = "system.@system[0].hostname"
LED = omega_network.LED_TRIGGER
ADDRESS = "network.wlan.ipaddr"
STA = omega_network.STA_DISABLED
RADIO = omega_network.RADIO_DISABLED
TRIGGERS = omega_network.LED_MODES
CONFIGS = ("wireless", "network", "system", "onion")
SETUP = omega_network.CONSOLE_SETUP
INSTALL = omega_network.CONSOLE_INSTALL
PENDING = "uci-pending.json"
NTP = "system.ntp.enabled"
CHRONY = Path("/etc/chrony/conf.d/omegapi.conf")
RUNLEVEL = Path("/etc/rc2.d")


def query(hw, service, method):
    if service == "gps" and method == "info":
        return json.loads(
            hw.run(
                "/usr/local/sbin/omega-serial",
                "gps",
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout
        )
    if service == "system" and method == "board":
        return {
            "hostname": socket.gethostname(),
            "kernel": os.uname().release,
            "system": os.uname().machine,
            "model": "OmegaPI",
            "release": {
                "distribution": "Debian",
                "version": hw.read(Path("/etc/debian_version")),
            },
        }
    if method != "status" or service not in INTERFACES:
        raise ValueError("Use ubus list to see the available services")
    iface = INTERFACES[service]
    if not (hw.WLAN.parent / iface).is_dir():
        return {"up": False, "available": False, "device": iface, "ipv4-address": []}
    info = json.loads(
        hw.run(
            "ip",
            "-j",
            "-4",
            "address",
            "show",
            "dev",
            iface,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
    )
    addresses = [
        {"address": str(ipaddress.IPv4Address(row["local"])), "mask": row["prefixlen"]}
        for link in info
        for row in link["addr_info"]
        if row["family"] == "inet"
    ]
    return {
        "up": bool(addresses),
        "available": True,
        "device": iface,
        "l3_device": iface,
        "ipv4-address": addresses,
    }


def ubus(hw, argv):
    services = ["gps", "system", *INTERFACES]
    if argv[:1] == ["list"] and len(argv) <= 2:
        for service in services:
            if len(argv) == 1 or argv[1] == service:
                print(service)
        return
    if (
        len(argv) in (3, 4)
        and argv[0] == "call"
        and (len(argv) == 3 or argv[3] == "{}")
    ):
        print(json.dumps(query(hw, argv[1], argv[2]), indent=2))
        return
    raise ValueError("Usage: ubus list | ubus call SERVICE METHOD")


def canonical(key):
    return (
        key.replace("wireless.ap.", AP + ".", 1)
        if key.startswith("wireless.ap.")
        else key
    )


def validate(hw, key, value):
    if key == ADDRESS:
        return omega_network.ap_address(value)
    if (key == SETUP and value == "1") or (key == INSTALL and value in ("1", "2")):
        return value
    if key == NTP:
        if not CHRONY.is_file():
            raise ValueError("The time client requires the full OmegaPI image")
        if value in ("0", "1"):
            return value
    if key in (STA, RADIO, AP + ".hidden") and value in ("0", "1"):
        return value
    if key == "wireless.radio0.channel" and value in {str(i) for i in range(1, 12)}:
        return value
    if key == LED and value in TRIGGERS:
        return value
    if key == HOST and re.fullmatch(
        r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", value
    ):
        return value
    if key.endswith((".key", ".ssid", ".password")):
        raise ValueError(
            "Use wifisetup -ap edit -ssid NAME and enter the passphrase at the prompt"
        )
    raise ValueError(
        "Unsupported setting or value. Run uci show to inspect this Debian port."
    )


def read_options(hw):
    data = {
        "onion.console": "console",
        SETUP: "1",
        INSTALL: "0",
        "system.@system[0]": "system",
        HOST: socket.gethostname(),
        "system.@led[0]": "led",
        "system.@led[0].sysfs": hw.LED.name,
        LED: "default-on",
        "wireless.radio0": "wifi-device",
        "wireless.sta": "wifi-iface",
        RADIO: "0",
        STA: "0",
        "network.wlan": "interface",
        ADDRESS: omega_network.active_address(hw),
    }
    if "Debian ext4 persistent root" in hw.read(hw.ORIGIN).splitlines():
        hw.check_storage()
        settings = omega_network.preferences(hw)
        data.update(
            {k: settings[k] for k in (RADIO, STA, LED, SETUP, INSTALL) if k in settings}
        )
    if CHRONY.is_file():
        data["system.ntp"] = "timeserver"
        data[NTP] = "1" if any(RUNLEVEL.glob("S*chrony")) else "0"
        data["system.ntp.enable_server"] = "0"
    profiles = omega_network.manage(hw, {"role": "ap", "action": "list"})["results"]
    if profiles:
        profile = profiles[0]
        data.update(
            {
                AP: "wifi-iface",
                AP + ".mode": "ap",
                AP + ".ssid": profile["ssid"],
                AP + ".encryption": "psk2",
                AP + ".hidden": str(int(profile["hidden"])),
                "wireless.radio0.channel": str(profile["channel"]),
                ADDRESS: profile["address"],
            }
        )
    return data


def matches(key, path):
    return not path or key == path or key.startswith(path + ".")


def stage(hw, edits):
    if edits:
        hw.config(PENDING, json.dumps(edits))
    else:
        (hw.RUN / PENDING).unlink(missing_ok=True)


def commit(hw, edits):
    if not edits:
        return
    hw.check_storage(create=True)
    request = {}
    for key, field in [
        (ADDRESS, "address"),
        (AP + ".hidden", "hidden"),
        ("wireless.radio0.channel", "channel"),
    ]:
        if key in edits:
            request[field] = {
                "hidden": lambda v: v == "1",
                "address": str,
                "channel": int,
            }[field](edits[key])
    saved = omega_network.preferences(hw)
    if request:
        with contextlib.redirect_stdout(sys.stderr):
            omega_network.manage(hw, {"role": "ap", "action": "edit", **request})
    if NTP in edits:
        enable = edits[NTP] == "1"
        was_enabled = any(RUNLEVEL.glob("S*chrony"))

        def on_boot(active):
            hw.run(
                "/usr/sbin/update-rc.d",
                "chrony",
                "enable" if active else "disable",
                capture_output=True,
                timeout=15,
            )

        on_boot(enable)
        try:
            hw.run(
                "/etc/init.d/chrony",
                "start" if enable else "stop",
                capture_output=True,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            on_boot(was_enabled)
            raise
    if HOST in edits:
        hw.run("/usr/local/sbin/onion", "hostname", "set", edits[HOST])
    if LED in edits:
        hw.run("/usr/local/sbin/omega", "led", TRIGGERS[edits[LED]])
    preferences = {
        k: v for k, v in edits.items() if k in (RADIO, STA, LED, SETUP, INSTALL)
    }
    if preferences:
        omega_network.write_preferences(hw, {**saved, **preferences})
    if request or STA in edits or RADIO in edits:
        print(
            "Saved. Run wifi reload from UART to apply the network changes.",
            file=sys.stderr,
        )


def uci(hw, argv):
    opt = argparse.ArgumentParser(prog="uci", description=__doc__, allow_abbrev=False)
    opt.add_argument("-q", action="store_true", help="Suppress error text")
    opt.add_argument(
        "action", choices=("show", "get", "set", "changes", "commit", "revert")
    )
    opt.add_argument("path", nargs="?", default="")
    args = opt.parse_args(argv)
    path = canonical(args.path)
    state = hw.RUN / PENDING
    staged = json.loads(hw.read(state)) if state.is_file() else {}
    if not isinstance(staged, dict):
        raise ValueError("Invalid staged settings")
    for k, v in staged.items():
        validate(hw, k, v)
    if args.action == "set":
        key, sep, value = path.partition("=")
        if not sep:
            raise ValueError("Expected SECTION.OPTION=VALUE")
        staged[key] = validate(hw, key, value)
        stage(hw, staged)
        return
    if args.action == "commit" and path and path not in CONFIGS:
        raise ValueError("Commit one of wireless, network, system or onion")
    selected = {k: v for k, v in staged.items() if matches(k, path)}
    if args.action in ("commit", "revert"):
        if args.action == "commit":
            commit(hw, selected)
        stage(hw, {k: v for k, v in staged.items() if k not in selected})
        return
    if args.action == "changes":
        data = selected
    else:
        data = {**read_options(hw), **staged}
        data = {k: v for k, v in data.items() if matches(k, path)}
        if not data or (args.action == "get" and path not in data):
            raise ValueError("Entry not found")
        if args.action == "get":
            print(data[path])
            return
    for key, value in data.items():
        print(f"{key}={shlex.quote(value)}")


def main(program, argv):
    import omegapi_hw as hw

    if program == "ubus":
        return ubus(hw, argv)
    if os.geteuid():
        raise ValueError("Run uci as root")
    os.umask(0o077)
    hw.RUN.mkdir(mode=0o700, exist_ok=True)
    with (hw.RUN / "wifi.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if program == "console-install-tool":
            options = argparse.ArgumentParser(
                prog=program, description="Verify and start the bundled OmegaPI console"
            )
            options.add_argument(
                "--check", action="store_true", help="Verify files only"
            )
            return omega_network.install_console(
                hw, check_only=options.parse_args(argv).check
            )
        return uci(hw, argv)


if __name__ == "__main__":
    cmd = Path(sys.argv[0]).name
    try:
        main(cmd, sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if "-q" not in sys.argv:
            print(f"{cmd}: {error}", file=sys.stderr)
        sys.exit(1)
