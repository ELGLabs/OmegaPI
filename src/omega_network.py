# SPDX-License-Identifier: GPL-2.0-only
"""Wi-Fi profile operations shared by the native CLI and the compatibility tools.

The first release stored one JSON object. Keep that format for one station,
and use a list for two or more. Never serialize a PSK into command output.
"""

import argparse
import contextlib
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIMIT = 12
DEFAULT_AP = "192.168.3.1"
# Only visit the channels that the OmegaPI AP and station can use.
FREQUENCIES = tuple(str(2407 + 5 * ch) for ch in range(1, 12))


FORWARDING = Path("/proc/sys/net/ipv4/conf")


def ap_address(value):
    """Constrain the local gateway to one /24 in the private 192.168 range."""
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"192\.168\.(?:0|[1-9][0-9]{0,2})\.1", value)
        or int(value.split(".")[2]) > 255
    ):
        raise ValueError("Use a local address like 192.168.9.1")
    return value


def active_address(hw):
    path = hw.RUN / "ap-address"
    return ap_address(hw.read(path)) if path.is_file() else DEFAULT_AP


def ap_subnet(hw):
    return ipaddress.ip_network(active_address(hw) + "/24", strict=False)


SHARE_TABLE = "omegapi_share"
SHARE_RULES = """\
create table ip omegapi_share
add chain ip omegapi_share input { type filter hook input priority -5; policy accept; }
add rule ip omegapi_share input iifname != "ap0" ip daddr 192.168.3.1 udp dport 53 drop
add rule ip omegapi_share input iifname != "ap0" ip daddr 192.168.3.1 tcp dport 53 drop
add chain ip omegapi_share forward { type filter hook forward priority -5; policy accept; }
add rule ip omegapi_share forward iifname "ap0" oifname "wlan0" ip saddr 192.168.3.0/24 ct state { new, established, related } counter accept
add rule ip omegapi_share forward iifname "wlan0" oifname "ap0" ip daddr 192.168.3.0/24 ct state { established, related } counter accept
add rule ip omegapi_share forward iifname "ap0" drop
add rule ip omegapi_share forward oifname "ap0" drop
add rule ip omegapi_share forward iifname "wlan0" drop
add chain ip omegapi_share postrouting { type nat hook postrouting priority srcnat; policy accept; }
add rule ip omegapi_share postrouting iifname "ap0" oifname "wlan0" ip saddr 192.168.3.0/24 counter masquerade
"""


def uplink_ready(hw):
    if not (hw.RUN / "station").exists() or not hw.connected_channel():
        return False
    output = hw.run(
        "ip",
        "-j",
        "-4",
        "route",
        "show",
        "dev",
        "wlan0",
        capture_output=True,
        text=True,
        timeout=5,
    )
    routes = [r.get("dst") for r in json.loads(output.stdout)]
    if "default" not in routes:
        return False
    local = ap_subnet(hw)
    for dst in routes:
        if (
            dst
            and dst != "default"
            and local.overlaps(ipaddress.ip_network(dst, strict=False))
        ):
            raise RuntimeError(f"The router overlaps the Omega AP subnet {local}")
    return True


def stop_sharing(hw):
    state = hw.RUN / "sharing.json"
    if not state.exists():
        return
    previous = json.loads(hw.read(state))
    for name in ("ap0", "wlan0"):
        path = FORWARDING / name / "forwarding"
        if path.exists() and previous[name] == "0":
            hw.write(path, "0")
    hw.run("nft", "delete", "table", "ip", SHARE_TABLE)
    state.unlink()


def start_sharing(hw):
    """Limit forwarding to the access point and its Wi-Fi uplink."""
    state = hw.RUN / "sharing.json"
    if state.exists():
        raise RuntimeError("Internet sharing is already active")
    before = {
        name: hw.read(FORWARDING / name / "forwarding") for name in ("ap0", "wlan0")
    }
    rules = SHARE_RULES.replace("192.168.3.0/24", str(ap_subnet(hw))).replace(
        DEFAULT_AP, active_address(hw)
    )
    hw.run("nft", "-f", "-", input=rules, text=True, capture_output=True)
    try:
        hw.config("sharing.json", json.dumps(before))
        for name in ("wlan0", "ap0"):
            if before[name] == "0":
                hw.write(FORWARDING / name / "forwarding", "1")
    except BaseException:
        if state.exists():
            stop_sharing(hw)
        else:
            hw.run("nft", "delete", "table", "ip", SHARE_TABLE)
        raise


def start_dhcp(hw, shared):
    address = active_address(hw)
    subnet = ap_subnet(hw)
    relay = (
        [
            "--no-hosts",
            "--domain-needed",
            "--bogus-priv",
            "--dhcp-option=3," + address,
            "--dhcp-option=6," + address,
        ]
        if shared
        else ["--port=0", "--dhcp-option=3", "--dhcp-option=6"]
    )
    hw.run(
        "dnsmasq",
        "--conf-file=/dev/null",
        "--interface=ap0",
        "--bind-interfaces",
        "--except-interface=lo",
        f"--dhcp-range={subnet[100]},{subnet[150]},255.255.255.0,1h",
        *relay,
        "--dhcp-leasefile=" + str(hw.RUN / "leases"),
        "--pid-file=" + str(hw.RUN / "dnsmasq.pid"),
    )
    hw.wait_for(lambda: hw.daemon_pid("dnsmasq"), "DHCP server did not start")


def start_services(hw):
    try:
        if uplink_ready(hw):
            start_sharing(hw)
            try:
                start_dhcp(hw, True)
            except BaseException:
                hw.stop("dnsmasq")
                stop_sharing(hw)
                raise
            return True
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(
            "Cannot share the router connection. Keeping the local AP:",
            exc,
            file=sys.stderr,
        )
    start_dhcp(hw, False)
    return False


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
    items = [
        dict(
            ssid=p.ssid,
            no_dhcp=p.no_dhcp,
            key=k,
            **({"disabled": True} if getattr(p, "disabled", False) else {}),
        )
        for p, k in entries
    ]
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


def decode_ssid(value):
    """iw renders non-ASCII bytes and backslashes as hex escape sequences."""
    raw = re.sub(
        rb"\\x([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), value.encode()
    )
    if not 1 <= len(raw) <= 32:
        return None
    try:
        text = raw.decode()
    except UnicodeDecodeError:
        return None
    return text if text.isprintable() and text.strip() else None


def parse_scan(text, max_age_ms=None):
    results = {}
    for block in re.split(r"^BSS ", text, flags=re.M)[1:]:
        if max_age_ms is not None:
            age = re.search(r"^[ \t]*last seen: (\d+) ms ago", block, re.M)
            if not age or int(age[1]) > max_age_ms:
                continue
        name = re.search(r"^[ \t]*SSID: ([^\r\n]*)", block, re.M)
        freq = re.search(r"^[ \t]*freq: (\d+)", block, re.M)
        power = re.search(r"^[ \t]*signal: (-?\d+)", block, re.M)
        if not (name and freq and power):
            continue
        ssid = decode_ssid(name[1])
        signal_dbm = int(power[1])
        channel = (int(freq[1]) - 2407) // 5
        if not 1 <= channel <= 11 or not ssid:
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


def unique_address(hw, interface, peer):
    """Resolve a duplicate only on the inactive interface, never on the live AP."""
    before = hw.read(interface / "address")
    if not peer.exists() or hw.read(peer / "address") != before:
        return None
    if int(hw.read(interface / "flags"), 16) & 1:
        raise RuntimeError("Cannot change the address of an active Wi-Fi interface")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", before):
        raise ValueError("Invalid wireless address")
    mac = bytearray.fromhex(before.replace(":", ""))
    mac[0] = (mac[0] | 2) & 0xFE
    others = {hw.read(p) for p in interface.parent.glob("*/address")}
    for i in range(128, 256):
        alternate = mac.copy()
        alternate[5] ^= i
        if alternate.hex(":") not in others:
            hw.run(
                "ip",
                "link",
                "set",
                interface.name,
                "address",
                alternate.hex(":"),
                capture_output=True,
            )
            return before
    raise RuntimeError("No local address available for Wi-Fi")


@contextlib.contextmanager
def scan_interface(hw):
    iface = hw.WLAN
    if not iface.is_dir():
        raise RuntimeError("Wi-Fi interface wlan0 is missing")
    if int(hw.read(iface / "flags"), 16) & 1:
        yield
        return
    previous = unique_address(hw, iface, iface.parent / "ap0")
    up = False
    try:
        hw.run("ip", "link", "set", "wlan0", "up", capture_output=True)
        up = True
        yield
    finally:
        if up:
            hw.run("ip", "link", "set", "wlan0", "down", capture_output=True)
        if previous:
            hw.run(
                "ip", "link", "set", "wlan0", "address", previous, capture_output=True
            )


def scan(hw):
    try:
        with scan_interface(hw):
            for attempt in range(3):
                start = time.monotonic()
                try:
                    output = hw.run(
                        "iw",
                        "dev",
                        "wlan0",
                        "scan",
                        "freq",
                        *FREQUENCIES,
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=7,
                    )
                    return parse_scan(output.stdout)
                except subprocess.TimeoutExpired:
                    # iw can miss a fast completion between triggering the scan
                    # and subscribing to its event. Read the kernel's results
                    # without starting a second scan or showing stale networks.
                    output = hw.run(
                        "iw",
                        "dev",
                        "wlan0",
                        "scan",
                        "dump",
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=5,
                    )
                    age = int(1000 * (time.monotonic() - start))
                    return parse_scan(output.stdout, max_age_ms=age)
                except subprocess.CalledProcessError as exc:
                    if "(-16)" not in str(exc.stderr) or attempt == 2:
                        raise
                    time.sleep(0.5)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            "Wi-Fi scan timed out. Try again in a few seconds."
        ) from None
    except subprocess.CalledProcessError as exc:
        error = str(exc.stderr)
        if "(-16)" in error or "busy" in error.lower():
            raise RuntimeError(
                "Wi-Fi is busy. Wait a few seconds and scan again."
            ) from None
        if "not unique" in error.lower():
            raise RuntimeError(
                "The station and access point have the same address."
            ) from None
        if "(-132)" in error or "RF-kill" in error:
            raise RuntimeError("Wi-Fi is blocked. Check rfkill on the board.") from None
        raise RuntimeError(
            "The Wi-Fi driver could not start a scan. Check wlan0."
        ) from None


def public(role, entries):
    return [
        dict(
            ssid=p.ssid,
            encryption="psk2",
            enabled=not getattr(p, "disabled", False),
            priority=i + 1,
            **(
                {
                    "channel": p.channel,
                    "hidden": getattr(p, "hidden", False),
                    "address": getattr(p, "address", DEFAULT_AP),
                }
                if role == "ap"
                else {"dhcp": not p.no_dhcp}
            ),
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
    if (
        action in ("info", "remove", "priority", "edit", "enable", "disable")
        and found is None
    ):
        raise ValueError("Network not saved")
    if action == "info":
        return [entries[found]]
    if action == "remove":
        entries.pop(found)
    elif action in ("enable", "disable"):
        if role != "station":
            raise ValueError("Use the serial console for AP changes")
        entries[found][0].disabled = action == "disable"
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
            hidden = req.get(
                "hidden", getattr(old[0], "hidden", False) if old else False
            )
            if type(hidden) is not bool:
                raise ValueError("Expected a boolean hidden setting")
            address = ap_address(
                req.get(
                    "address",
                    getattr(old[0], "address", DEFAULT_AP) if old else DEFAULT_AP,
                )
            )
            item = (
                argparse.Namespace(
                    ssid=name, channel=channel, hidden=hidden, address=address
                ),
                key,
            )
        else:
            item = (
                argparse.Namespace(
                    ssid=name,
                    no_dhcp=old[0].no_dhcp if old else False,
                    disabled=getattr(old[0], "disabled", False) if old else False,
                ),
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
        if getattr(profile[0], "disabled", False):
            continue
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
    if action == "overview":
        return {
            "status": manage(hw, {"action": "status"}),
            "saved": manage(hw, {"action": "list", "role": "station"}),
            "ap": manage(hw, {"action": "list", "role": "ap"}),
        }
    if action == "status":
        link = subprocess.run(
            ["iw", "dev", "wlan0", "link"], text=True, capture_output=True, timeout=5
        )
        match = re.search(r"^\s*SSID: (.+)$", link.stdout, re.M)
        signal = re.search(r"^\s*signal:\s*(-?\d+) dBm", link.stdout, re.M)
        name = hw.RUN / "ap-ssid"
        return {
            "persistent": persistent,
            "station": decode_ssid(match[1]) if match else None,
            "signal": int(signal[1]) if signal else None,
            "sharing": (hw.RUN / "sharing.json").exists() and bool(match),
            "ap": hw.read(name) if name.exists() else None,
            "address": active_address(hw) if name.exists() else None,
            "local": hw.read(hw.RUN / "mdns") if (hw.RUN / "mdns").is_file() else None,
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
                        ssid=hw.read(hw.RUN / "ap-ssid"),
                        channel=int(channel[1]),
                        address=active_address(hw),
                        hidden="ignore_broadcast_ssid=1" in conf.splitlines(),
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
