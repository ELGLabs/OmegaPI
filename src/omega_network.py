# SPDX-License-Identifier: GPL-2.0-only
"""Wi-Fi profile operations shared by the native CLI and the compatibility tools.

The first release stored one JSON object. Keep that format for one station,
and use a list for two or more. Never serialize a PSK into command output.
"""

import argparse
import contextlib
import hashlib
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
CONSOLE_ROOT = Path("/usr/local/lib/omegapi-web")
CONSOLE_SETUP = "onion.console.setup"
CONSOLE_INSTALL = "onion.console.install"
DEFAULT_AP = "192.168.3.1"
RADIO_DISABLED = "wireless.radio0.disabled"
STA_DISABLED = "wireless.sta.disabled"
LED_TRIGGER = "system.@led[0].trigger"
LED_MODES = {
    "none": "off",
    "default-on": "on",
    "heartbeat": "heartbeat",
    "timer": "timer",
}


def preferences(hw):
    path = hw.PROFILES / "settings.json"
    if not path.exists():
        return {}
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024:
        raise ValueError("Invalid board settings")
    data = json.loads(hw.read(path))
    validate_preferences(data)
    return data


def validate_preferences(data):
    options = {
        CONSOLE_SETUP: ("1",),
        CONSOLE_INSTALL: ("1", "2"),
        RADIO_DISABLED: ("0", "1"),
        STA_DISABLED: ("0", "1"),
        LED_TRIGGER: LED_MODES,
    }
    if not isinstance(data, dict) or any(
        k not in options or not isinstance(v, str) or v not in options[k]
        for k, v in data.items()
    ):
        raise ValueError("Invalid board settings")


def write_preferences(hw, settings):
    validate_preferences(settings)
    hw.check_storage(create=True)
    with tempfile.NamedTemporaryFile("w", dir=hw.PROFILES, delete=False) as output:
        temp = Path(output.name)
        try:
            json.dump(settings, output)
            output.flush()
            os.fsync(output.fileno())
            os.replace(temp, hw.PROFILES / "settings.json")
        finally:
            temp.unlink(missing_ok=True)


def verify_console():
    """Check the bundled console and both variants of the precompressed files."""
    assets = json.loads((CONSOLE_ROOT / "assets.json").read_bytes())
    required = {"index.html", "console.css", "console.js", "apps.json", "locale.js"}
    if not isinstance(assets, dict) or not required <= assets.keys():
        raise ValueError("The local console manifest is incomplete")
    for name, sha in assets.items():
        if Path(name).name != name or name in ("", ".", ".."):
            raise ValueError("Invalid console asset path")
        file = CONSOLE_ROOT / "public" / name
        if file.is_symlink() or not file.is_file():
            raise ValueError("Missing console file: " + name)
        with file.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != sha:
                raise ValueError("Modified console file: " + name)
    return len(assets)


def console_ready(hw):
    """Complete a pending install only once the AP console is running."""
    if not (hw.PROFILES / "settings.json").exists():
        return
    settings = preferences(hw)
    if CONSOLE_INSTALL in settings:
        del settings[CONSOLE_INSTALL]
        write_preferences(hw, settings)


def install_console(hw, *, check_only=False):
    count = verify_console()
    print(f"Verified {count} bundled web files")
    if check_only:
        return
    if not (hw.RUN / "ap").exists():
        print("The console starts with the Omega access point.")
        return
    hw.run("/usr/local/sbin/omega-web", "start", timeout=130)
    hw.run("/usr/local/sbin/omega-web", "status", timeout=10)
    console_ready(hw)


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


def station_bssid(value):
    """A station can follow the SSID or stay on one unicast access point."""
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", value
    ):
        raise ValueError("Use a six-byte BSSID such as 02:00:00:00:00:01")
    if int(value[:2], 16) & 1 or value == "00:00:00:00:00:00":
        raise ValueError("Use a unicast BSSID")
    return value.lower()


def ap_subnet(hw):
    return ipaddress.ip_network(active_address(hw) + "/24", strict=False)


SHARE_TABLE = "omegapi_share"
LAN = ipaddress.ip_network("192.168.100.0/24")


def forwarding_rules(hw, uplink, downstream):
    """Only the requested downstream networks may initiate forwarded traffic."""
    if (
        uplink not in ("wlan0", "lan0")
        or not downstream
        or uplink in downstream
        or set(downstream) - {"ap0", "lan0"}
    ):
        raise ValueError("Invalid forwarding interfaces")
    rules = [
        "create table ip omegapi_share",
        "add chain ip omegapi_share input { type filter hook input priority -5; policy accept; }",
        "add chain ip omegapi_share forward { type filter hook forward priority -5; policy accept; }",
        "add chain ip omegapi_share postrouting { type nat hook postrouting priority srcnat; policy accept; }",
    ]
    for name in downstream:
        net = LAN if name == "lan0" else ap_subnet(hw)
        for protocol in ("udp", "tcp"):
            rules.append(
                f'add rule ip omegapi_share input iifname != "{name}" ip daddr {net[1]} {protocol} dport 53 drop'
            )
        rules += [
            f'add rule ip omegapi_share forward iifname "{name}" oifname "{uplink}" ip saddr {net} ct state {{ new, established, related }} counter accept',
            f'add rule ip omegapi_share forward iifname "{uplink}" oifname "{name}" ip daddr {net} ct state {{ established, related }} counter accept',
            f'add rule ip omegapi_share postrouting iifname "{name}" oifname "{uplink}" ip saddr {net} counter masquerade',
        ]
    for name in (*downstream, uplink):
        rules.append(f'add rule ip omegapi_share forward iifname "{name}" drop')
        rules.append(f'add rule ip omegapi_share forward oifname "{name}" drop')
    return "\n".join(rules) + "\n"


def uplink_ready(hw, uplink="wlan0", subnet=None):
    if uplink == "wlan0" and (
        not (hw.RUN / "station").exists() or not hw.connected_channel()
    ):
        return False
    output = hw.run(
        "ip",
        "-j",
        "-4",
        "route",
        "show",
        "dev",
        uplink,
        capture_output=True,
        text=True,
        timeout=5,
    )
    routes = [r.get("dst") for r in json.loads(output.stdout)]
    if "default" not in routes:
        return False
    local = subnet or ap_subnet(hw)
    for dst in routes:
        if (
            dst
            and dst != "default"
            and local.overlaps(ipaddress.ip_network(dst, strict=False))
        ):
            raise RuntimeError(f"The router overlaps the Omega subnet {local}")
    return True


def stop_sharing(hw):
    state = hw.RUN / "sharing.json"
    if not state.exists():
        return
    previous = json.loads(hw.read(state))
    for name in ("ap0", "wlan0", "lan0"):
        path = FORWARDING / name / "forwarding"
        if previous.get(name) == "0" and path.exists():
            hw.write(path, "0")
    hw.run("nft", "delete", "table", "ip", SHARE_TABLE)
    state.unlink()


def start_sharing(hw, uplink="wlan0", downstream=("ap0",)):
    state = hw.RUN / "sharing.json"
    if state.exists():
        raise RuntimeError("Internet sharing is already active")
    rules = forwarding_rules(hw, uplink, downstream)
    before = {
        name: hw.read(FORWARDING / name / "forwarding")
        for name in (*downstream, uplink)
    }
    hw.run("nft", "-f", "-", input=rules, text=True, capture_output=True)
    try:
        hw.config("sharing.json", json.dumps(before))
        for name in (uplink, *downstream):
            if before[name] == "0":
                hw.write(FORWARDING / name / "forwarding", "1")
    except BaseException:
        if state.exists():
            stop_sharing(hw)
        else:
            hw.run("nft", "delete", "table", "ip", SHARE_TABLE)
        raise


def start_dhcp(hw, shared, wired=False):
    subnet = LAN if wired else ap_subnet(hw)
    address = str(subnet[1])
    name = "dnsmasq-lan" if wired else "dnsmasq"
    device = "lan0" if wired else "ap0"
    duration = "12h" if wired else "1h"
    leases = "wired-leases" if wired else "leases"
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
        "--interface=" + device,
        "--bind-interfaces",
        "--except-interface=lo",
        f"--dhcp-range={subnet[100]},{subnet[150]},255.255.255.0,{duration}",
        *relay,
        "--dhcp-leasefile=" + str(hw.RUN / leases),
        "--pid-file=" + str(hw.RUN / (name + ".pid")),
    )
    hw.wait_for(lambda: hw.daemon_pid(name), "DHCP server did not start")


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


WIRED = ("client", "router", "host", "bridge")


def wired_mode(hw):
    state = hw.RUN / "ethernet.json"
    if not state.is_file():
        return "off"
    mode = json.loads(hw.read(state))["mode"]
    if mode not in WIRED:
        raise RuntimeError("Unexpected Ethernet state")
    return mode


def nic_info(hw):
    ports = json.loads(
        hw.run(
            "ip",
            "-j",
            "addr",
            "show",
            "dev",
            "lan0",
            capture_output=True,
            text=True,
            timeout=6,
        ).stdout
    )
    if len(ports) != 1 or ports[0].get("master"):
        raise RuntimeError("Expected an independent Ethernet port named lan0")
    return ports[0]


def stop_wired(hw, refresh=True):
    """Only stop services and release leases created by this command."""
    path = hw.RUN / "ethernet.json"
    mode = wired_mode(hw)
    if mode == "off":
        return
    active = json.loads(hw.read(path))
    ap = (hw.RUN / "ap").exists()
    if mode in ("bridge", "router"):
        if mode == "router" and ap:
            hw.stop("dnsmasq")
        stop_sharing(hw)
    if mode in ("host", "bridge"):
        hw.stop("dnsmasq-lan")
        if any(row.get("local") == str(LAN[1]) for row in nic_info(hw)["addr_info"]):
            hw.run("ip", "addr", "del", f"{LAN[1]}/24", "dev", "lan0")
    else:
        hw.stop("dhclient-lan")
        for item in nic_info(hw)["addr_info"]:
            if item["family"] == "inet" and item["local"] == active.get("lease"):
                address = ipaddress.ip_interface(f"{item['local']}/{item['prefixlen']}")
                hw.run("ip", "addr", "del", str(address), "dev", "lan0")
        # dhclient records a DNS configuration when it obtains a lease.
        # Preserve any change an administrator made since that transaction.
        resolv = Path("/etc/resolv.conf")
        if (
            active.get("after") is not None
            and resolv.is_file()
            and not resolv.is_symlink()
            and resolv.read_text() == active["after"]
        ):
            resolv.write_text(active["before"])
    for name in active["down"]:
        hw.run("ip", "link", "set", name, "down")
    path.unlink()
    if refresh and ap:
        if mode == "router":
            start_dhcp(hw, False)
        elif mode == "bridge" and active.get("shared"):
            start_sharing(hw)


def start_wired(hw, mode):
    if mode not in WIRED:
        raise ValueError("Unknown wired mode")
    if wired_mode(hw) != "off":
        raise RuntimeError("Run onion ethernet off before switching modes")
    if not (hw.WLAN.parent / "lan0").exists():
        raise RuntimeError("No Ethernet port (lan0)")
    ap = (hw.RUN / "ap").exists()
    station = (hw.RUN / "station").exists()
    if mode == "router" and not ap:
        raise RuntimeError("Enable the local access point first")
    if mode in ("client", "router") and station:
        raise RuntimeError(
            "Disconnect the Wi-Fi station before selecting a wired uplink"
        )
    if mode in ("host", "bridge"):
        if ap and ap_subnet(hw).overlaps(LAN):
            raise RuntimeError("Move the access point away from 192.168.100.0/24 first")
        if mode == "bridge" and not uplink_ready(hw, "wlan0", LAN):
            raise RuntimeError("Connect Wi-Fi to a router first")
        routes = json.loads(
            hw.run(
                "ip", "-j", "-4", "route", "show", capture_output=True, text=True
            ).stdout
        )
        if any(
            row.get("dst")
            and row["dst"] != "default"
            and LAN.overlaps(ipaddress.ip_network(row["dst"], strict=False))
            for row in routes
        ):
            raise RuntimeError("Ethernet host subnet 192.168.100.0/24 is in use")
    link = nic_info(hw)
    if any(a["family"] == "inet" for a in link["addr_info"]):
        raise RuntimeError(
            "lan0 already has an IPv4 address. Leave existing settings in place."
        )
    interfaces = [name for name in ("eth0", "lan0") if (hw.WLAN.parent / name).is_dir()]
    down = [
        name
        for name in interfaces
        if not int(hw.read(hw.WLAN.parent / name / "flags"), 16) & 1
    ]
    state = {
        "mode": mode,
        "down": down[::-1],
        "shared": (hw.RUN / "sharing.json").exists(),
    }
    hw.config("ethernet.json", json.dumps(state))
    try:
        for name in down:
            hw.run("ip", "link", "set", name, "up")
        if mode in ("host", "bridge"):
            hw.run("ip", "addr", "add", f"{LAN[1]}/24", "dev", "lan0")
            if mode == "bridge":
                stop_sharing(hw)
                targets = ("lan0", "ap0") if state["shared"] and ap else ("lan0",)
                start_sharing(hw, "wlan0", targets)
            start_dhcp(hw, mode == "bridge", wired=True)
        else:
            start_wired_client(hw, state)
            if mode == "router":
                if not uplink_ready(hw, "lan0"):
                    raise RuntimeError("No Ethernet gateway")
                hw.stop("dnsmasq")
                start_sharing(hw, "lan0")
                start_dhcp(hw, True)
    except BaseException:
        stop_wired(hw)
        raise


def start_wired_client(hw, state):
    resolv = Path("/etc/resolv.conf")
    if not resolv.is_file() or resolv.is_symlink():
        raise RuntimeError("The Ethernet client requires the stock Debian resolver")
    state["before"] = resolv.read_text()
    hw.wait_for(
        lambda: hw.read(hw.WLAN.parent / "lan0/carrier") == "1",
        "No Ethernet carrier",
        8,
    )
    try:
        hw.run(
            "dhclient",
            "-4",
            "-1",
            "-pf",
            str(hw.RUN / "dhclient-lan.pid"),
            "-lf",
            str(hw.RUN / "dhclient-lan.leases"),
            "lan0",
            timeout=90,
        )
    finally:
        state["after"] = resolv.read_text()
        for item in nic_info(hw)["addr_info"]:
            if item["family"] == "inet":
                state["lease"] = item["local"]
                break
        hw.config("ethernet.json", json.dumps(state))
    if not state.get("lease"):
        raise RuntimeError("The Ethernet port did not receive an IPv4 lease")
    if (hw.RUN / "ap").exists():
        uplink_ready(hw, "lan0")


def saved_wired(hw):
    path = hw.PROFILES / "ethernet-mode"
    if not path.exists():
        return "off"
    hw.check_storage()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16:
        raise ValueError("Invalid saved Ethernet mode")
    mode = hw.read(path)
    if mode not in WIRED:
        raise ValueError("Invalid saved Ethernet mode")
    return mode


def save_wired(hw, mode):
    if mode not in (*WIRED, "off"):
        raise ValueError("Unknown wired mode")
    hw.check_storage(create=True)
    path = hw.PROFILES / "ethernet-mode"
    if mode == "off":
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile("w", dir=hw.PROFILES, delete=False) as output:
        temp = Path(output.name)
        try:
            output.write(mode + "\n")
            output.flush()
            os.fsync(output.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def restore_wired(hw):
    """An unplugged cable must never tear down the rescue AP."""
    try:
        mode = saved_wired(hw)
        if mode != "off" and wired_mode(hw) == "off":
            start_wired(hw, mode)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print("Cannot restore Ethernet:", exc, file=sys.stderr)


def wired_command(hw, mode, remember=False):
    persistent = "Debian ext4 persistent root" in hw.read(hw.ORIGIN).splitlines()
    save = remember and persistent and mode != "check"
    if save:
        hw.check_storage(create=True)
    if mode == "off":
        stop_wired(hw)
    elif mode != "check":
        start_wired(hw, mode)
    if save:
        try:
            save_wired(hw, mode)
        except (OSError, ValueError, RuntimeError):
            if mode != "off":
                stop_wired(hw)
            raise
    data = nic_info(hw)
    return {
        "interface": "lan0",
        "link": data["operstate"],
        "mode": wired_mode(hw),
        "saved": saved_wired(hw) if persistent else "off",
        "persistent": persistent,
        "addresses": [a["local"] for a in data["addr_info"]],
    }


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
            **({"bssid": p.bssid} if getattr(p, "bssid", None) else {}),
        )
        for p, k in entries
    ]
    for data in items:
        hw.parse_profile(role, data)
    with tempfile.NamedTemporaryFile("w", dir=hw.PROFILES, delete=False) as f:
        temp = Path(f.name)
        try:
            # A twelve-entry list of escaped UTF-8 SSIDs can exceed the
            # reader's size limit. Keep the on-disk representation bounded.
            json.dump(items, f, ensure_ascii=False, separators=(",", ":"))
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
        if freq[1] not in FREQUENCIES or not ssid:
            continue
        channel = (int(freq[1]) - 2407) // 5
        # Restrict the authentication suite to the RSN block. An adjacent
        # WPA1 record, FT/PSK or PSK/SHA-256 alone is not a WPA-PSK offer.
        rsn = re.search(
            r"^[ \t]*RSN:[^\n]*\n((?:[ \t]+\*[^\n]*(?:\n|$))*)", block, re.M
        )
        suites = (
            re.search(r"Authentication suites:\s*([^\n]*)", rsn[1]) if rsn else None
        )
        wpa2 = bool(suites and "PSK" in suites[1].split())
        previous = results.get(ssid)
        if previous and (wpa2, signal_dbm) <= (
            previous["encryption"] == "psk2",
            previous["signal"],
        ):
            continue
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


def retryable_scan(error):
    text = (str(error.stderr or "") + " " + str(error.stdout or "")).lower()
    return any(
        token in text
        for token in (
            "(-16)",
            "resource busy",
            "(-11)",
            "try again",
            "scan aborted",
            "(-100)",
            "network is down",
        )
    )


def scan_link(hw, *args):
    for attempt in range(3):
        try:
            return hw.run(
                "ip", "link", "set", "wlan0", *args, capture_output=True, timeout=4
            )
        except subprocess.CalledProcessError as exc:
            if not retryable_scan(exc) or attempt == 2:
                raise
            time.sleep(0.25 * (attempt + 1))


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
        scan_link(hw, "up")
        up = True
        yield
    finally:
        if up:
            scan_link(hw, "down")
        if previous:
            scan_link(hw, "address", previous)


def scan(hw):
    try:
        with scan_interface(hw):
            start = time.monotonic()
            for attempt in range(5):
                remaining = 15 if not attempt else 15 - (time.monotonic() - start)
                if remaining <= 0:
                    raise RuntimeError(
                        "Wi-Fi is busy. Wait a few seconds and scan again."
                    )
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
                        timeout=min(7, remaining),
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
                    if not retryable_scan(exc) or attempt == 4:
                        raise
                    time.sleep(min(0.5 * (attempt + 1), remaining))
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
            **({"bssid": p.bssid} if getattr(p, "bssid", None) else {}),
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
    if "bssid" in req and (role != "station" or action not in ("add", "edit", "set")):
        raise ValueError("A BSSID belongs to a saved station")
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
            bssid = req.get("bssid", getattr(old[0], "bssid", None) if old else None)
            if bssid is not None:
                bssid = station_bssid(bssid)
            item = (
                argparse.Namespace(
                    ssid=name,
                    bssid=bssid,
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


def uplink_status(hw, iface, connected):
    """Report local facts without probing the Internet or scanning the radio."""
    if not connected:
        return {"route": False, "overlap": False, "routerAddress": None}
    try:
        output = hw.run(
            "ip",
            "-j",
            "-4",
            "route",
            "show",
            "dev",
            iface,
            capture_output=True,
            text=True,
            timeout=5,
        )
        routes = json.loads(output.stdout)
        gateway = next((r for r in routes if r.get("dst") == "default"), None)
        local = ap_subnet(hw)
        overlap = any(
            r.get("dst") not in (None, "default")
            and local.overlaps(ipaddress.ip_network(r["dst"], strict=False))
            for r in routes
        )
        address = gateway.get("gateway") if gateway else None
        return {
            "route": gateway is not None,
            "overlap": overlap,
            "routerAddress": str(ipaddress.IPv4Address(address)) if address else None,
        }
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"route": None, "overlap": None, "routerAddress": None}


def flag(hw, name, enabled):
    """Keep only empty markers in the private run directory, never a profile."""
    if not hw.RUN.is_dir():
        return
    path = hw.RUN / name
    if enabled:
        path.touch(mode=0o600)
    else:
        path.unlink(missing_ok=True)


def restore(hw, stations, ap, *, boot=False):
    """Keep AP recovery bounded even when many saved networks are absent."""
    config = preferences(hw)
    if config.get(RADIO_DISABLED) == "1":
        print("Saved radio setting is disabled. Enable it over UART.")
        flag(hw, "station-failed", False)
        flag(hw, "wifi-pending", False)
        return
    if config.get(STA_DISABLED) == "1" or wired_mode(hw) in ("client", "router"):
        stations = []
    stations = [s for s in stations if not getattr(s[0], "disabled", False)]
    deadline = time.monotonic() + 90 if ap and stations else None
    if len(stations) > 1:
        try:
            visible = {row["ssid"] for row in scan(hw) if row["encryption"] == "psk2"}
        except (OSError, RuntimeError, subprocess.SubprocessError):
            visible = set()
        # Stable partition. Missing names may be hidden or briefly out of range.
        stations.sort(key=lambda s: s[0].ssid not in visible)
    error = None
    for profile in stations:
        if deadline is not None and deadline - time.monotonic() < 2:
            error = RuntimeError("Router connection timed out. Restoring local Wi-Fi.")
            break
        try:
            if deadline is None:
                hw.start_client(*profile)
            else:
                hw.start_client(*profile, deadline=deadline)
            error = None
            break
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            error = exc
    flag(hw, "station-failed", error is not None)
    if ap:
        hw.start_ap(*ap)
    if error:
        if boot and ap:
            # start_ap finished, including local DHCP. A missing router must
            # not make the first-boot monitor report a failed local network.
            print("Router unavailable. Local Wi-Fi is ready.", file=sys.stderr)
            return
        raise error
    flag(hw, "wifi-pending", False)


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
        freq = re.search(r"^[ \t]*freq:\s*(\d+)", link.stdout, re.M)
        name = hw.RUN / "ap-ssid"
        uplink = "lan0" if wired_mode(hw) == "router" else "wlan0"
        connected = bool(match or uplink == "lan0")
        routes = uplink_status(hw, uplink, connected)
        ap_config = hw.RUN / "hostapd.conf"
        settings = preferences(hw) if persistent else {}
        active = None
        if name.is_file() and ap_config.is_file():
            active = re.search(r"^channel=(\d+)$", hw.read(ap_config), re.M)
        return {
            **routes,
            "persistent": persistent,
            "pending": (hw.RUN / "wifi-pending").is_file(),
            "stationFailed": not connected and (hw.RUN / "station-failed").is_file(),
            "radioDisabled": settings.get(RADIO_DISABLED) == "1",
            "stationDisabled": settings.get(STA_DISABLED) == "1",
            "station": decode_ssid(match[1]) if match else None,
            "signal": int(signal[1]) if signal else None,
            "sharing": (hw.RUN / "sharing.json").exists()
            and connected
            and routes["route"] is True
            and not routes["overlap"]
            and name.is_file(),
            "uplink": uplink,
            "ap": name.read_text().rstrip("\n") if name.is_file() else None,
            "address": active_address(hw) if name.exists() else None,
            "local": hw.read(hw.RUN / "mdns") if (hw.RUN / "mdns").is_file() else None,
            "ssh": bool(hw.daemon_pid("sshd")),
            "channel": (int(freq[1]) - 2407) // 5
            if freq and freq[1] in FREQUENCIES
            else None,
            "apChannel": int(active[1]) if active else None,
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
                        ssid=(hw.RUN / "ap-ssid").read_text().rstrip("\n"),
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
        flag(hw, "wifi-pending", True)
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
        settings = preferences(hw)
        stations = profiles(hw, "station")
        ap = hw.load_profile("ap")
        if (
            (not ap or settings.get(RADIO_DISABLED) == "1")
            and (hw.RUN / "ap").exists()
            and not args.allow_ap_stop
        ):
            raise RuntimeError(
                "Reload would stop the AP. Use the serial console and --allow-ap-stop to disable it."
            )
        wired = wired_mode(hw)
        if (
            wired in ("host", "bridge")
            and ap
            and getattr(ap[0], "address", DEFAULT_AP) == str(LAN[1])
        ):
            raise RuntimeError(
                "Choose another AP subnet before reloading Ethernet host mode"
            )
        if wired == "router":
            stations = []
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        hw.down_ap()
        hw.down_client()
        try:
            restore(hw, stations, ap)
        finally:
            if wired in ("bridge", "router") and wired_mode(hw) == "off":
                start_wired(hw, wired)
