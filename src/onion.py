#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Onion command spellings on OmegaPI. Never emulate OpenWrt firmware writes."""

import argparse
import fcntl
import json
import os
import platform
import re
import shutil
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
    if (
        MDNS.exists()
        and Path("/run/omegapi/ap").exists()
        and subprocess.run([str(MDNS), "restart"], check=False, timeout=12).returncode
    ):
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
                [*cli, "-c", "tracking"],
                check=False,
                capture_output=True,
                text=True,
                timeout=5,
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


RESOLUTIONS = ("320x240", "640x480", "800x600", "1280x720")


def camera_settings(action, value=None):
    """Select defaults for local MJPEG snapshots without starting a server."""
    folder = ETC / "omegapi"
    path = folder / "camera"
    if action in ("setup", "status") and value is not None:
        raise ValueError("Use setup or status without an extra value")
    if action == "resolution" and value not in RESOLUTIONS:
        raise ValueError("Choose " + ", ".join(RESOLUTIONS))
    if action == "fps" and not re.fullmatch(r"(?:[1-9]|[12][0-9]|30)", value or ""):
        raise ValueError("Choose a capture rate from 1 to 30 fps")
    if folder.is_symlink() or path.is_symlink():
        raise ValueError("Unexpected camera settings path")
    size, fps = "640x480", 0
    if action != "setup" and path.exists():
        if not path.is_file() or path.stat().st_size > 23:
            raise ValueError("Invalid camera settings")
        match = re.fullmatch(r"(\d+x\d+) (\d{1,2})\n", path.read_text(), re.ASCII)
        if not match or match[1] not in RESOLUTIONS or int(match[2]) > 30:
            raise ValueError("Run onion mjpg-streamer setup to reset camera settings")
        size, fps = match[1], int(match[2])
    if action == "resolution":
        size = value
    elif action == "fps":
        fps = int(value)
    elif action == "setup":
        fps = 15
    if action != "status":
        folder.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(f"{size} {fps}\n")
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
    return {"resolution": size, "fps": fps or "auto", "mode": "snapshot"}


def doctor(hw, root=Path("/")):
    """Report local facts. Exclude names, addresses, identifiers and profile data."""
    import omega_network

    report = {}
    tips = []
    origin = hw.read(hw.ORIGIN).splitlines() if hw.ORIGIN.is_file() else []
    persistent = "Debian ext4 persistent root" in origin
    temporary = any("tmpfs upper" in line for line in origin)
    report["root"] = "persistent" if persistent else "ram" if temporary else "unknown"
    report["debian"] = (root / "etc/debian_version").read_text().strip()
    report["kernel"] = platform.release()
    report["freeMiB"] = shutil.disk_usage(root).free // (1 << 20)
    memory = (root / "proc/meminfo").read_text()
    for key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
        match = re.search(r"^" + key + r":\s+(\d+) kB", memory, re.MULTILINE)
        report[key + "MiB"] = int(match[1]) // 1024 if match else None
    swap = root / "proc/swaps"
    report["zram"] = swap.is_file() and any(
        row.split()[:1] == ["/dev/zram0"] for row in swap.read_text().splitlines()
    )
    if temporary:
        tips.append("This is a RAM session. Copy out important files before power-off.")
    elif not persistent:
        tips.append("Boot mode is unknown. Check /run/omega-origin before updating.")
    elif report["freeMiB"] < 32:
        tips.append("Leave at least 32 MiB free before a console update.")
    if (root / "etc/omegapi-first-login").exists():
        tips.append("Wait for first boot to finish before updating.")
    try:
        dock = omega_docks.snapshot(
            omega_docks.selected(hw.PROFILES / "dock"), hw.MUX, hw.ONEWIRE
        )
        report["dock"] = dock["id"]
        report["gpioModePins"] = len(dock["pins"])
        report["muxGroups"] = sum(
            omega_docks.file_for(group, hw.MUX).is_file() for group in dock["mux"]
        )
    except (ValueError, OSError, RuntimeError):
        report["dock"] = None
        tips.append("Check the selected Dock and pin modes before using GPIO.")
    try:
        state = omega_network.manage(hw, {"action": "status"})
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        state = {}
        tips.append("Cannot read Wi-Fi status. Check omega wifi status from UART.")
    report.update(
        ap=bool(state["ap"]) if "ap" in state else None,
        station=bool(state["station"]) if "station" in state else None,
        uplink=state.get("uplink"),
        signalDbm=state.get("signal"),
        route=state.get("route"),
        sharing=state.get("sharing"),
        pending=state.get("pending"),
        ssh=state.get("ssh"),
    )
    if state.get("radioDisabled"):
        tips.append("Saved settings disable Wi-Fi. Change them from UART.")
    elif state.get("pending"):
        tips.append(
            "Saved Wi-Fi changes are pending. Apply them from the Wi-Fi app or UART."
        )
    if state.get("stationFailed"):
        tips.append("Router join failed. Check its password and 2.4 GHz channel.")
    if state.get("overlap"):
        tips.append("Choose a different access point subnet in Wi-Fi.")
    elif (report["station"] or report["uplink"] == "lan0") and report["route"] is False:
        tips.append("No default route. Check DHCP on the upstream router.")
    if report["station"] and (report["signalDbm"] or 0) < -75:
        tips.append(
            "Weak signal. Move closer to the router and check the antenna with power off."
        )
    try:
        report["web"] = (
            subprocess.run(
                [str(root / "usr/local/sbin/omega-web"), "status"],
                check=False,
                timeout=5,
                capture_output=True,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        report["web"] = None
    if report["ap"] and not report["web"]:
        tips.append("The AP is on. Check omega-web status from UART.")
    try:
        clock = clock_status()
        report["clockSynced"] = clock["synchronized"] if clock["available"] else None
    except (OSError, ValueError):
        report["clockSynced"] = None
    if report["clockSynced"] is False and report["route"]:
        tips.append("Check onion time status before using HTTPS or apt.")
    report["tips"] = tips
    return report


def doctor_text(report):
    def state(key):
        return {True: "on", False: "off", None: "unknown"}[report.get(key)]

    def mib(key):
        return "unknown" if report.get(key) is None else str(report[key]) + " MiB"

    dock = omega_docks.NAMES.get(report["dock"], "unknown")
    lines = [
        f"Debian {report['debian']}   Linux {report['kernel']}   Root {report['root']}",
        f"Free space {mib('freeMiB')}   Available memory {mib('MemAvailableMiB')}   zram {state('zram')}",
        f"Dock profile {dock}   Pins in GPIO mode {report.get('gpioModePins', 'unknown')}",
        f"AP {state('ap')}   SSH {state('ssh')}   Web {state('web')}",
        f"Router Wi-Fi {state('station')}   Sharing {state('sharing')}   Clock sync {state('clockSynced')}",
    ]
    if report["signalDbm"] is not None:
        lines.append(f"Router signal {report['signalDbm']} dBm")
    return "\n".join(lines + ["- " + tip for tip in report["tips"]])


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
        help="JSON output for OS, doctor, time and Ethernet queries",
    )
    p.add_argument("-v", "--version", action="version", version="OmegaPI " + VERSION)
    sub = p.add_subparsers(dest="topic", required=True)
    sub.add_parser("doctor", help="Check this board without changing settings")
    cam = sub.add_parser("mjpg-streamer", help="Configure local USB camera snapshots")
    cam.add_argument("action", choices=("setup", "status", "resolution", "fps"))
    cam.add_argument("value", nargs="?")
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
    if args.topic == "doctor":
        import omegapi_hw

        report = doctor(omegapi_hw)
        print(json.dumps(report) if args.j else doctor_text(report))
        return 0
    if args.topic == "mjpg-streamer":
        if args.action == "status":
            result = camera_settings(args.action, args.value)
        else:
            if os.geteuid():
                raise ValueError("Run camera setup as root")
            with open("/run/omegapi-camera.lock", "a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                result = camera_settings(args.action, args.value)
    elif args.topic == "os":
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
