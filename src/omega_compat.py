#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""A narrow bridge from documented Omega2 commands to native Debian services."""

import argparse
import base64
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
import time
import urllib.parse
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
ZONE = "system.@system[0].zonename"
TIMEZONE = Path("/etc/timezone")


SERVICES = {
    "gps": ("info",),
    "iwinfo": ("devices", "info"),
    "i2c_exp": ("status", "pwm-exp", "relay-exp", "oled-exp"),
    "system": ("board", "info"),
    "network.device": ("status",),
    "network.interface": ("dump",),
    **{name: ("status",) for name in INTERFACES},
    "onion": (
        "status",
        "gpio",
        "fast-gpio",
        "omega-led",
        "rgb-led",
        "i2c-scan",
        "wifi-scan",
        "wifi-setup",
    ),
}


def fields(data, accepted, required=()):
    if (
        not isinstance(data, dict)
        or data.keys() - set(accepted)
        or set(required) - data.keys()
    ):
        raise ValueError("Unexpected or missing arguments")


def system_info():
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in (
            "MemTotal",
            "MemFree",
            "MemAvailable",
            "Buffers",
            "Cached",
            "Shmem",
            "SwapTotal",
            "SwapFree",
        ):
            memory[name] = int(value.split()[0]) * 1024
    return {
        "uptime": int(float(Path("/proc/uptime").read_text().split()[0])),
        "localtime": int(time.time()),
        "load": [
            round(float(v) * 65536)
            for v in Path("/proc/loadavg").read_text().split()[:3]
        ],
        "memory": {
            k: memory[v]
            for k, v in {
                "total": "MemTotal",
                "free": "MemFree",
                "available": "MemAvailable",
                "buffered": "Buffers",
                "cached": "Cached",
                "shared": "Shmem",
            }.items()
            if v in memory
        },
        "swap": {"total": memory["SwapTotal"], "free": memory["SwapFree"]},
    }


def network_devices(hw, data):
    fields(data, ("name",))
    aliases = {"ra0": "ap0", "apcli0": "wlan0", "eth0.1": "lan0"}
    devices = ("ap0", "wlan0", "lan0", "eth0", "lo")
    if "name" in data and data["name"] not in (*devices, *aliases):
        raise ValueError("Unknown network device")
    result = {}
    for device in devices:
        folder = hw.WLAN.parent / device
        if not folder.is_dir():
            continue
        try:
            state = hw.read(folder / "operstate")
            result[device] = {
                "name": device,
                "up": bool(int(hw.read(folder / "flags"), 16) & 1),
                "carrier": state == "up",
                "present": True,
                "macaddr": hw.read(folder / "address"),
                "mtu": int(hw.read(folder / "mtu")),
                "statistics": {
                    k: int(hw.read(folder / "statistics" / k))
                    for k in (
                        "rx_packets",
                        "tx_packets",
                        "rx_bytes",
                        "tx_bytes",
                        "rx_errors",
                        "tx_errors",
                    )
                },
            }
        except FileNotFoundError:
            # Virtual access points can disappear while reloading the radio.
            continue
    for name, device in aliases.items():
        if device in result:
            result[name] = {**result[device], "name": name, "device": device}
    if "name" in data:
        return result.get(
            data["name"], {"present": False, "up": False, "name": data["name"]}
        )
    return result


RADIOS = {"ra0": "ap0", "apcli0": "wlan0", "ap0": "ap0", "wlan0": "wlan0"}


def radio_info(hw, method, data):
    """Read only the board's own live interfaces. Do not trigger a scan."""
    if method == "devices":
        fields(data, ())
        return {
            "devices": [
                name for name in ("ap0", "wlan0") if (hw.WLAN.parent / name).is_dir()
            ]
        }
    fields(data, ("device",), ("device",))
    if not isinstance(data["device"], str) or data["device"] not in RADIOS:
        raise ValueError("Use ap0, wlan0, ra0 or apcli0")
    iface = RADIOS[data["device"]]
    if not (hw.WLAN.parent / iface).is_dir():
        raise ValueError(f"{iface} is not active")

    def read(command):
        return hw.run(
            "iw", "dev", iface, command, capture_output=True, text=True, timeout=5
        ).stdout

    info = read("info")
    result = {"mode": "Master" if iface == "ap0" else "Client"}
    phy = re.search(r"^[ \t]*wiphy (\d+)$", info, re.MULTILINE)
    if phy:
        result["phy"] = "phy" + phy[1]
    power = re.search(r"^[ \t]*txpower (-?\d+)(?:\.\d+)? dBm", info, re.MULTILINE)
    if power:
        result["txpower"] = int(power[1])
    if iface == "ap0":
        match = re.search(r"^[ \t]*ssid ([^\n\r]+)$", info, re.MULTILINE)
        bssid = re.search(r"^[ \t]*addr ([a-fA-F0-9:]{17})$", info, re.MULTILINE)
        freq = re.search(r"^[ \t]*channel \d+ \((\d+) MHz\)", info, re.MULTILINE)
    else:
        link = read("link")
        match = re.search(r"^[ \t]*SSID: ([^\n\r]+)$", link, re.MULTILINE)
        bssid = re.search(r"^Connected to ([a-fA-F0-9:]{17}) ", link, re.MULTILINE)
        freq = re.search(r"^[ \t]*freq: (\d+)", link, re.MULTILINE)
        signal = re.search(r"^[ \t]*signal: (-?\d+) dBm", link, re.MULTILINE)
        if signal:
            result["signal"] = int(signal[1])
    if match:
        ssid = omega_network.decode_ssid(match[1])
        if ssid:
            result["ssid"] = ssid
    if bssid:
        result["bssid"] = bssid[1].upper()
    if freq and freq[1] in omega_network.FREQUENCIES:
        result["frequency"] = int(freq[1])
        result["channel"] = (int(freq[1]) - 2407) // 5
    return result


def iwinfo(hw, argv):
    if argv in (["--help"], ["-h"]):
        print("iwinfo [ap0|wlan0|ra0|apcli0 [info]]")
        return
    if len(argv) > 2 or (len(argv) == 2 and argv[1] != "info"):
        raise ValueError("Use iwinfo DEVICE info for local wireless status")
    devices = argv[:1] or radio_info(hw, "devices", {})["devices"]
    for name in devices:
        item = radio_info(hw, "info", {"device": name})
        ssid = (
            json.dumps(item["ssid"], ensure_ascii=False)
            if "ssid" in item
            else "unknown"
        )
        print(f"{name:9} ESSID: {ssid}")
        print("          Access Point:", item.get("bssid", "Not-Associated"))
        band = f" ({item['frequency'] / 1000:.3f} GHz)" if "frequency" in item else ""
        print(
            f"          Mode: {item['mode']}  Channel: {item.get('channel', 'unknown')}{band}"
        )
        for key, label in (("txpower", "Tx-Power"), ("signal", "Signal")):
            if key in item:
                print(f"          {label}: {item[key]} dBm")


def onion_gpio(hw, payload, fast=False):
    fields(payload, ("command", "params"), ("command", "params"))
    command = payload["command"]
    params = payload["params"]
    fields(params, ("gpio", "value"), ("gpio",))
    number = str(params["gpio"])
    if not re.fullmatch("[0-9]{1,2}", number):
        raise ValueError("Expected an Omega GPIO number")
    pin = int(number)
    if fast:
        if command not in (
            "read",
            "set",
            "get-direction",
            "set-input",
            "set-output",
            "release",
        ):
            raise ValueError("Unsupported fast-gpio command")
        if (command == "set") != ("value" in params) or (
            command == "set" and str(params["value"]) not in ("0", "1")
        ):
            raise ValueError("Only set takes a value, either 0 or 1")
        args = [command, str(pin)]
        if command == "set":
            args.append(str(params["value"]))
        response = hw.run(
            "/usr/local/sbin/fast-gpio",
            "-u",
            *args,
            text=True,
            capture_output=True,
            timeout=10,
        )
        return json.loads(response.stdout)
    if command not in (
        "get",
        "set",
        "set-direction",
        "get-direction",
        "status",
        "release",
    ):
        raise ValueError("Unsupported GPIO command")
    if (command in ("set", "set-direction")) != ("value" in params):
        raise ValueError("Only set and set-direction take a value")
    value = str(params.get("value", ""))
    if command == "set" and value not in ("0", "1"):
        raise ValueError("Use GPIO value 0 or 1")
    if command == "set-direction" and value not in ("in", "input", "out", "output"):
        raise ValueError("Use input or output")

    def execute(mode, bit=None):
        return hw.gpio(argparse.Namespace(pin=pin, mode=mode, value=bit), quiet=True)

    out = {"success": True, "pin": str(pin)}
    with (hw.RUN / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if command == "release":
            execute("release")
            return out
        if command == "set-direction":
            if value in ("input", "in"):
                execute("input")
            else:
                execute("set", 0)
        if command == "set":
            if execute("direction") != "output":
                raise ValueError("Use set-direction output before set")
            execute("set", int(value))
        if command in ("get", "set", "status"):
            out["value"] = execute("get")
        if command in ("get-direction", "set-direction", "status"):
            out["direction"] = execute("direction")
    return out


def onion_wifi(hw, method, data):
    if method == "wifi-scan":
        fields(data, ("device",))
        if data.get("device", "wlan0") not in ("ra0", "apcli0", "wlan0"):
            raise ValueError("Use ra0, apcli0 or wlan0")
        request = {"action": "scan"}
    else:
        fields(data, ("command", "base64", "params"), ("command",))
        action = data["command"]
        if action not in (
            "list",
            "scan",
            "info",
            "status",
            "add",
            "edit",
            "priority",
            "remove",
            "enable",
            "disable",
        ):
            raise ValueError("Use wifisetup for this operation")
        params = data.get("params", {})
        fields(
            params,
            (
                "ap",
                "ssid",
                "password",
                "auth",
                "encr",
                "move",
                "channel",
                "hidden",
                "bssid",
            ),
        )
        encoded = data.get("base64", False)
        if type(encoded) is not bool or type(params.get("ap", False)) is not bool:
            raise ValueError("ap and base64 must be booleans")
        if any(
            params.get(k, "psk2") not in ("psk2", "wpa2", "wpa2-psk")
            for k in ("auth", "encr")
        ):
            raise ValueError("Use WPA2 PSK")
        role = "ap" if params.get("ap") else "station"
        request = {"action": action, "role": role}
        allowed = (
            {"ssid"} if action in ("info", "remove", "enable", "disable") else set()
        )
        if action in ("add", "edit"):
            allowed = (
                {"ssid", "password", "channel", "hidden"}
                if role == "ap"
                else {"ssid", "password", "bssid"}
            )
        if action == "priority":
            allowed = {"ssid", "move"}
        if role == "ap" and action in ("remove", "disable", "enable", "priority"):
            raise ValueError("Use a local serial console to change AP availability")
        for k, v in params.items():
            if k in ("auth", "encr", "ap"):
                continue
            if k not in allowed:
                raise ValueError("Unexpected Wi-Fi parameter")
            if k in ("ssid", "password", "bssid"):
                if not isinstance(v, str):
                    raise ValueError("Expected a string")
                if encoded:
                    try:
                        v = base64.b64decode(v, validate=True).decode()
                    except ValueError:
                        raise ValueError("Invalid base64 text") from None
            request[k] = None if k == "bssid" and v == "auto" else v
        if action in ("add", "edit") and not any(
            k in request for k in ("password", "channel", "hidden", "bssid")
        ):
            raise ValueError("Missing Wi-Fi changes")
    # The CLI owns the radio lock. Pass secrets only through its input stream.
    raw = hw.run(
        "/usr/local/sbin/omega",
        "wifi",
        "manage",
        input=json.dumps(request),
        text=True,
        capture_output=True,
        timeout=40,
    )
    response = json.loads(raw.stdout)
    if method == "wifi-scan":
        for row in response["results"]:
            row.update(channel=str(row["channel"]), signalStrength=str(row["signal"]))
    if request["action"] in ("add", "edit", "priority", "remove", "enable", "disable"):
        response["pending"] = True
    return response


def onion_call(hw, method, data):
    if method == "status":
        fields(data, ())
        return {"status": "good"}
    if os.geteuid():
        raise ValueError("Run hardware commands as root")
    hw.RUN.mkdir(mode=0o700, exist_ok=True)
    if method in ("gpio", "fast-gpio"):
        return onion_gpio(hw, data, fast=method == "fast-gpio")
    if method in ("wifi-scan", "wifi-setup"):
        return onion_wifi(hw, method, data)
    if method == "omega-led":
        fields(data, ("read_triggers", "set_trigger"))
        if data.get("read_triggers") is True and "set_trigger" not in data:
            supported = {t.strip("[]") for t in hw.read(hw.LED / "trigger").split()}
            return {"triggers": [t for t in TRIGGERS if t in supported]}
        trigger = data.get("set_trigger")
        if (
            "read_triggers" in data
            or not isinstance(trigger, str)
            or trigger not in TRIGGERS
        ):
            raise ValueError("Choose a supported LED trigger")
        hw.run(
            "/usr/local/sbin/omega",
            "led",
            TRIGGERS[trigger],
            capture_output=True,
            timeout=8,
        )
        return {"trigger": trigger}
    if method == "rgb-led":
        fields(data, ("command", "params"), ("command", "params"))
        fields(data["params"], ("colour",), ("colour",))
        colour = data["params"]["colour"]
        if (
            data["command"] != "set"
            or not isinstance(colour, str)
            or not re.fullmatch(r"(?:0[xX]|#)?[0-9a-fA-F]{6}", colour)
        ):
            raise ValueError("Expected set and an RGB colour")
        hw.run("/usr/local/sbin/expled", colour, capture_output=True, timeout=20)
        return {"colour": colour}
    if method == "i2c-scan":
        fields(data, ())
        with (hw.RUN / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if hw.mux_mode("i2c") != "i2c":
                raise ValueError("Select I2C mode before scanning")
            table = hw.run(
                "i2cdetect", "-y", "0", text=True, capture_output=True, timeout=12
            ).stdout
        devices = []
        for row in table.splitlines():
            if re.match(r"^[0-7]0:", row):
                devices.extend(
                    "0x" + addr
                    for addr in row[3:].split()
                    if re.fullmatch("[0-7][0-9a-f]", addr)
                )
        return {"devices": devices}
    raise ValueError("Unsupported Onion method")


def expansion_args(method, data):
    """Map the documented i2c_exp object to the existing Debian drivers."""
    fields(
        data,
        ("command", "params", "option")
        if method == "oled-exp"
        else ("command", "params"),
        ("command",),
    )
    command = data["command"]
    params = data.get("params", {})
    if not isinstance(params, dict):
        raise ValueError("Expected expansion parameters")
    args = ["-j"]
    if method == "relay-exp":
        if command not in ("set", "get"):
            raise ValueError("Use set or get")
        required = ("channel", "state") if command == "set" else ("channel",)
        fields(params, (*required, "address"), required)
        if "address" in params:
            address = str(params["address"])
            if re.fullmatch("0[xX]2[0-7]", address):
                args.extend(["-a", address])
            elif re.fullmatch("[01]{3}", address):
                args.extend(["-s", address])
            else:
                raise ValueError(
                    "Expected DIP switches or an address from 0x20 to 0x27"
                )
        channel = str(params["channel"])
        if channel not in ("0", "1") and not (channel == "all" and command == "set"):
            raise ValueError("Expected relay channel 0 or 1")
        if command == "get":
            return args + ["read", channel]
        state = str(params["state"])
        if state not in ("on", "off", "1", "0"):
            raise ValueError("Use on or off")
        return args + [channel, state]
    if method == "pwm-exp":
        if command in ("init", "sleep"):
            fields(params, ())
            return args + ["-i" if command == "init" else "-s"]

        def numeric(key):
            raw = str(params[key])
            if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,8})?", raw):
                raise ValueError("Expected a nonnegative PWM value")
            return raw

        if command == "set":
            fields(
                params, ("channel", "duty", "delay", "frequency"), ("channel", "duty")
            )
            if "frequency" in params:
                args.extend(["-f", numeric("frequency")])
            values = [numeric("duty")]
            if "delay" in params:
                values.append(numeric("delay"))
        elif command == "set-period":
            fields(
                params, ("channel", "pulse", "period"), ("channel", "pulse", "period")
            )
            args.append("-p")
            values = [numeric("pulse"), numeric("period")]
        else:
            raise ValueError("Use init, set, set-period or sleep")
        channel = str(params["channel"])
        if channel != "all" and not re.fullmatch(r"[0-9]|1[0-5]", channel):
            raise ValueError("Use a channel from 0 to 15 or all")
        return args + [channel, *values]
    if method == "oled-exp" and command == "set":
        option = data.get("option", "")
        if option not in ("", "i", "c", "ic", "ci"):
            raise ValueError("Use i to initialize or c to clear")
        if option:
            args.append("-" + option)
        if not option and not params:
            raise ValueError("Missing OLED command")
        fields(
            params,
            (
                "power",
                "invert",
                "dim",
                "brightness",
                "writeByte",
                "cursor",
                "cursorPixel",
                "write",
                "scroll",
            ),
        )
        args.append("--")
        for name, value in params.items():
            if type(value) not in (str, int) or "\0" in str(value):
                raise ValueError("Expected OLED command text or a number")
            args.extend([name, str(value)])
        return args
    raise ValueError("Unsupported expansion command")


def expansion_call(hw, method, data):
    if method == "status":
        fields(data, ())
        return {"status": "good"}
    if os.geteuid():
        raise ValueError("Run hardware commands as root")
    argv = expansion_args(method, data)
    try:
        response = hw.run(
            "/usr/local/sbin/" + method,
            *argv,
            text=True,
            capture_output=True,
            timeout=14,
        )
    except subprocess.CalledProcessError:
        return {
            "status": "failure",
            "error": "Check the command, I2C mode and expansion wiring",
        }
    result = json.loads(response.stdout)
    out = {"status": "success"}
    if method == "relay-exp":
        channel = str(data["params"]["channel"])
        if data["command"] == "set":
            state = "1" if str(data["params"]["state"]) in ("1", "on") else "0"
        else:
            state = {"ON": "1", "OFF": "0"}[result["RELAY" + channel]]
        out.update(channel=channel, state=state)
    elif method == "oled-exp":
        option = data.get("option", "")
        out.update(
            options="-" + option if option else "",
            commands=shlex.join(argv[argv.index("--") + 1 :]),
        )
    return out


def query(hw, service, method, data=None):
    if method not in SERVICES.get(service, ()):
        raise ValueError("Use ubus -v list for supported calls")
    if data is None:
        data = {}
    if service == "i2c_exp":
        return expansion_call(hw, method, data)
    if service == "onion":
        return onion_call(hw, method, data)
    if service == "network.device":
        return network_devices(hw, data)
    if service == "iwinfo":
        return radio_info(hw, method, data)
    fields(data, ())
    if service == "network.interface":
        return {
            "interface": [
                {"interface": k.rsplit(".", 1)[-1], **query(hw, k, "status")}
                for k in INTERFACES
            ]
        }
    if service == "system" and method == "info":
        return system_info()
    if service == "gps" and method == "info":
        fix = json.loads(
            hw.run(
                "/usr/local/sbin/omega-serial",
                "gps",
                capture_output=True,
                text=True,
                timeout=15,
            ).stdout
        )
        if not fix.get("signal"):
            return {"signal": False}
        # One fresh local sample. Keep structured numbers in omega-serial,
        # and match the string fields used by ogps on the ubus adapter.
        return {
            **fix,
            "age": 0,
            "latitude": f"{fix['latitude']:.6f}",
            "longitude": f"{fix['longitude']:.6f}",
            "elevation": str(fix.get("altitude", "")),
            "course": str(fix.get("course", "")),
            "speed": str(fix.get("speed", "")),
        }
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
    verbose = argv[:1] == ["-v"]
    if verbose:
        argv = argv[1:]
    if argv[:1] == ["list"] and len(argv) <= 2:
        for service, methods in SERVICES.items():
            if len(argv) == 1 or argv[1] == service:
                print(service)
                if verbose:
                    for method in methods:
                        print("  " + method)
        return
    if not verbose and len(argv) in (3, 4) and argv[0] == "call":
        raw = argv[3] if len(argv) == 4 else "{}"
        if raw == "-":
            raw = sys.stdin.read(4097)
        if len(raw) > 4096:
            raise ValueError("Expected up to 4096 characters of JSON")
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, RecursionError):
            raise ValueError("Invalid JSON object") from None
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        print(json.dumps(query(hw, argv[1], argv[2], data), indent=2))
        return
    raise ValueError(
        "Usage: ubus [-v] list [SERVICE] | ubus call SERVICE METHOD [JSON|-]"
    )


def canonical(key):
    for alias, section in (
        ("wireless.ap", AP),
        ("wireless.ra0", "wireless.radio0"),
        ("wireless.client", "wireless.sta"),
        ("wireless.@wifi-iface[1]", "wireless.sta"),
        ("system.system", "system.@system[0]"),
    ):
        if key == alias or key.startswith(alias + "."):
            return section + key[len(alias) :]
    return key


def validate(hw, key, value):
    if key == ZONE:
        from zoneinfo import available_timezones

        if (
            re.fullmatch(r"[A-Za-z0-9_+/-]{1,96}", value)
            and value in available_timezones()
        ):
            return value
        raise ValueError("Choose an IANA time zone from onion time list")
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
        raise ValueError("Use wifisetup and enter the passphrase at the prompt")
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
        "wireless.sta.mode": "sta",
        "wireless.sta.network": "wwan",
        "wireless.sta.device": "radio0",
        RADIO: "0",
        STA: "0",
        "network.wlan": "interface",
        "network.wlan.proto": "static",
        "network.wlan.netmask": "255.255.255.0",
        "network.wlan.ifname": "ap0",
        "network.wwan": "interface",
        "network.wwan.proto": "dhcp",
        "network.wwan.ifname": "wlan0",
        "network.wan": "interface",
        "network.wan.ifname": "lan0",
        ADDRESS: omega_network.active_address(hw),
    }
    if "Debian ext4 persistent root" in hw.read(hw.ORIGIN).splitlines():
        hw.check_storage()
        settings = omega_network.preferences(hw)
        data.update(
            {k: settings[k] for k in (RADIO, STA, LED, SETUP, INSTALL) if k in settings}
        )
    if TIMEZONE.is_file():
        data[ZONE] = hw.read(TIMEZONE)
    version = omega_network.CONSOLE_ROOT / "VERSION"
    if version.is_file():
        data["onion.@onion[0]"] = "onion"
        data["onion.@onion[0].version"] = hw.read(version)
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
                AP + ".network": "wlan",
                AP + ".device": "radio0",
                AP + ".ssid": profile["ssid"],
                AP + ".encryption": "psk2",
                AP + ".hidden": str(int(profile["hidden"])),
                "wireless.radio0.channel": str(profile["channel"]),
                ADDRESS: profile["address"],
            }
        )
    stations = omega_network.manage(hw, {"role": "station", "action": "list"})[
        "results"
    ]
    for index, entry in enumerate(stations):
        section = f"wireless.@wifi-config[{index}]"
        data[section] = "wifi-config"
        data[section + ".ssid"] = entry["ssid"]
        data[section + ".encryption"] = entry["encryption"]
        data[section + ".disabled"] = str(int(not entry["enabled"]))
        if "bssid" in entry:
            data[section + ".bssid"] = entry["bssid"]
    preferred = next((item for item in stations if item["enabled"]), None)
    if preferred:
        data["wireless.sta.ssid"] = preferred["ssid"]
        data["wireless.sta.encryption"] = preferred["encryption"]
        if not preferred["dhcp"]:
            data["network.wwan.proto"] = "none"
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
    if ZONE in edits:
        hw.run("/usr/local/sbin/onion", "time", "set", edits[ZONE])
    if LED in edits:
        hw.run("/usr/local/sbin/omega", "led", TRIGGERS[edits[LED]])
    preferences = {
        k: v for k, v in edits.items() if k in (RADIO, STA, LED, SETUP, INSTALL)
    }
    if preferences:
        omega_network.write_preferences(hw, {**saved, **preferences})
        if STA in edits or RADIO in edits:
            omega_network.flag(hw, "wifi-pending", True)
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


def block_info(hw, argv):
    """List physical SD and USB partitions without mounting anything."""
    if len(argv) not in (1, 2) or argv[0] != "info":
        raise ValueError("Usage: block info [/dev/mmcblk0p2]")
    selected = argv[1] if len(argv) == 2 else None
    raw = hw.run(
        "lsblk",
        "--json",
        "--list",
        "--paths",
        "--output",
        "NAME,TYPE,FSTYPE,UUID,LABEL,MOUNTPOINT",
        capture_output=True,
        text=True,
        timeout=10,
    ).stdout
    entries = json.loads(raw)["blockdevices"]
    found = False
    for row in entries:
        name = row["name"]
        if row["type"] != "part" or not re.fullmatch(
            r"/dev/(?:mmcblk\d+p|sd[a-z]{1,2})[1-9][0-9]*", name
        ):
            continue
        if selected and name != selected:
            continue
        values = [
            f"{field}={json.dumps(row[key], ensure_ascii=False)}"
            for field, key in (
                ("UUID", "uuid"),
                ("LABEL", "label"),
                ("MOUNT", "mountpoint"),
                ("TYPE", "fstype"),
            )
            if row.get(key)
        ]
        print(name + ":", *values)
        found = True
    if selected and not found:
        raise ValueError("No matching partition")


def main(program, argv):
    if program in ("urlencode", "urldecode"):
        if len(argv) != 1:
            raise ValueError(f"Usage: {program} STRING")
        if program == "urlencode":
            print(urllib.parse.quote(argv[0], safe=""))
        else:
            print(urllib.parse.unquote(argv[0], errors="strict"))
        return
    import omegapi_hw as hw

    if program == "ubus":
        return ubus(hw, argv)
    if program == "block":
        return block_info(hw, argv)
    if program == "iwinfo":
        return iwinfo(hw, argv)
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
