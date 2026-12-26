# SPDX-License-Identifier: GPL-2.0-only
"""Wi-Fi profile operations shared by the native CLI and the compatibility tools.

The first release stored one JSON object. Keep that format for one station,
and use a list for two or more. Never serialize a PSK into command output.
"""

import argparse
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT = 12


def profiles(hw, role):
    data = hw.profile_data(role)
    if data is None:
        return []
    items = data if isinstance(data, list) else [data]
    if not 1 <= len(items) <= (LIMIT if role == "station" else 1):
        raise ValueError("Invalid number of Wi-Fi profiles")
    result = [hw.parse_profile(role, d) for d in items]
    if len({p.ssid for p, _ in result}) != len(result):
        raise ValueError("Duplicate network name")
    return result


def store(hw, role, entries):
    hw.check_storage(create=True)
    path = hw.profile_path(role)
    if not entries:
        path.unlink(missing_ok=True)
        return
    if len(entries) == 1:
        hw.save_profile(role, *entries[0])
        return
    if role != "station" or len(entries) > LIMIT:
        raise ValueError("Too many profiles")
    items = [dict(ssid=p.ssid, no_dhcp=p.no_dhcp, key=k) for p, k in entries]
    for data in items:
        hw.parse_profile(role, data)
    with tempfile.NamedTemporaryFile("w", dir=hw.PROFILES, delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(items, f)
            f.flush()
            os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def parse_scan(text):
    results = {}
    for block in re.split(r"^BSS ", text, flags=re.M)[1:]:
        name = re.search(r"^\s*SSID: ([^\r\n]{1,32})$", block, re.M)
        freq = re.search(r"^\s*freq: (\d+)", block, re.M)
        power = re.search(r"^\s*signal: (-?\d+)", block, re.M)
        if not (name and freq and power):
            continue
        ssid = name[1]
        signal_dbm = int(power[1])
        channel = (int(freq[1]) - 2407) // 5
        if not 1 <= channel <= 11 or not ssid.strip():
            continue
        if signal_dbm <= results.get(ssid, {}).get("signal", -200):
            continue
        wpa2 = "RSN:" in block and re.search(r"Authentication suites:.*\bPSK\b", block)
        results[ssid] = dict(
            ssid=ssid,
            channel=channel,
            signal=signal_dbm,
            encryption="psk2" if wpa2 else "unsupported",
        )
    return sorted(results.values(), key=lambda r: -r["signal"])[:48]


def scan(hw):
    iface = Path("/sys/class/net/wlan0")
    if not iface.exists():
        raise RuntimeError("No wlan0")
    was_down = not int(hw.read(iface / "flags"), 16) & 1
    if was_down:
        hw.run("ip", "link", "set", "wlan0", "up")
    try:
        output = hw.run(
            "iw",
            "dev",
            "wlan0",
            "scan",
            capture_output=True,
            text=True,
            errors="replace",
            timeout=25,
        )
        return parse_scan(output.stdout)
    finally:
        if was_down:
            hw.run("ip", "link", "set", "wlan0", "down")


def public(role, entries):
    return [
        dict(
            ssid=p.ssid,
            encryption="psk2",
            enabled=True,
            priority=i + 1,
            **({"channel": p.channel} if role == "ap" else {"dhcp": not p.no_dhcp}),
        )
        for i, (p, _) in enumerate(entries)
    ]


def update(hw, req, entries):
    role, action = req["role"], req["action"]
    name = req.get("ssid", "")
    found = next((i for i, (p, _) in enumerate(entries) if p.ssid == name), None)
    if action == "list":
        return entries
    if action == "clear":
        return []
    if role == "ap" and entries and action in ("edit", "info"):
        found = 0
    if action in ("info", "remove", "priority", "edit") and found is None:
        raise ValueError("Network not saved")
    if action == "info":
        return [entries[found]]
    if action == "remove":
        entries.pop(found)
    elif action == "priority":
        move = req.get("move")
        if role != "station" or move not in ("up", "down", "top", "bottom"):
            raise ValueError("Choose up, down, top or bottom for a station")
        i = {
            "up": max(0, found - 1),
            "down": min(len(entries) - 1, found + 1),
            "top": 0,
            "bottom": len(entries) - 1,
        }[move]
        entries.insert(i, entries.pop(found))
    elif action in ("add", "edit", "set"):
        if action == "add" and (found is not None or (role == "ap" and entries)):
            raise ValueError("Already saved. Use edit")
        if role == "ap" and entries:
            found = 0
        old = entries[found] if found is not None else None
        if not name and old:
            name = old[0].ssid
        hw.check_ssid(name)
        password = req.get("password")
        if password is None and old and name == old[0].ssid:
            key = old[1]
        else:
            if not isinstance(password, str):
                raise ValueError("A WPA2 passphrase is required for a new SSID")
            key = hw.wpa_key(name, password)
        if role == "ap":
            channel = req.get("channel", old[0].channel if old else 6)
            if type(channel) != int or not 1 <= channel <= 11:
                raise ValueError("Expected channel 1..11")
            item = argparse.Namespace(ssid=name, channel=channel), key
        else:
            item = (
                argparse.Namespace(ssid=name, no_dhcp=old[0].no_dhcp if old else False),
                key,
            )
        if found is None:
            if len(entries) >= LIMIT:
                raise ValueError("Remove a station profile first")
            entries.append(item)
        else:
            entries[found] = item
    else:
        raise ValueError("Unknown Wi-Fi operation")
    return entries


def restore(hw, stations, ap):
    """One radio. Try known networks in priority order, then restore the AP."""
    error = None
    for profile in stations:
        try:
            hw.start_client(*profile)
            error = None
            break
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            error = exc
    if ap:
        hw.start_ap(*ap)
    if error:
        raise error


def manage(hw, req):
    if not isinstance(req, dict) or not isinstance(req.get("action"), str):
        raise ValueError("Invalid network request")
    action = req["action"]
    persistent = "Debian ext4 persistent root" in hw.read(hw.ORIGIN).splitlines()
    role = req.get("role", "station")
    if role not in hw.ROLES:
        raise ValueError("Expected ap or station")
    if action == "scan":
        return {"results": scan(hw)}
    if action == "status":
        link = subprocess.run(
            ["iw", "dev", "wlan0", "link"], text=True, capture_output=True, timeout=5
        )
        match = re.search(r"^\s*SSID: (.+)$", link.stdout, re.M)
        name = hw.RUN / "ap-ssid"
        return {
            "persistent": persistent,
            "station": match[1] if match else None,
            "ap": hw.read(name) if name.exists() else None,
            "ssh": bool(hw.daemon_pid("sshd")),
            "channel": hw.connected_channel(),
        }
    if persistent:
        hw.check_storage()
    elif action not in ("list", "info"):
        raise RuntimeError(
            "Save profiles on a Persistent card. Use omega wifi for temporary settings."
        )
    entries = profiles(hw, role) if persistent else []
    if not persistent and role == "ap" and (hw.RUN / "ap-ssid").is_file():
        conf = hw.read(hw.RUN / "hostapd.conf")
        channel = re.search(r"^channel=(\d+)$", conf, re.M)
        if channel:
            entries = [
                (
                    argparse.Namespace(
                        ssid=hw.read(hw.RUN / "ap-ssid"), channel=int(channel[1])
                    ),
                    None,
                )
            ]
    changed = update(hw, dict(req, role=role), entries)
    if action not in ("list", "info"):
        with contextlib.redirect_stdout(sys.stderr):
            store(hw, role, changed)
    return {"results": public(role, changed), "persistent": persistent}


def command(hw, args):
    if args.mode == "manage":
        raw = sys.stdin.buffer.read(4097)
        if len(raw) > 4096:
            raise ValueError("Request too large")
        try:
            req = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError):
            raise ValueError("Invalid request") from None
        print(json.dumps({"success": True, **manage(hw, req)}))
    elif args.mode == "scan":
        print(json.dumps(scan(hw)))
    elif args.mode == "reload":
        hw.check_storage()
        stations = profiles(hw, "station")
        ap = hw.load_profile("ap")
        if not ap and (hw.RUN / "ap").exists() and not args.allow_ap_stop:
            raise RuntimeError(
                "No saved AP. Use the serial console and --allow-ap-stop to disable it."
            )
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        hw.down_ap()
        hw.down_client()
        restore(hw, stations, ap)
