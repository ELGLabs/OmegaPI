#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Omega2 hardware controls for Debian Bookworm. No pin writes during import."""

import argparse
import fcntl
import getpass
import hashlib
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RUN = Path("/run/omegapi")
GPIO = Path("/sys/class/gpio")
PWM = Path("/sys/class/pwm")
LED = Path("/sys/class/leds/amber:system")
# Pads free with the default Arduino Dock 2 mux. Access other functions through
# the corresponding Linux driver. In particular, never treat GPIO19 as PWM.
PINS = (0, 1, 2, 3, 14, 35, 36, 37)
ISP = (15, 16, 17, 19)
QUIET = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
AVR = [
    "avrdude",
    "-C",
    "+/etc/avrdude-omega.conf",
    "-c",
    "omegadock",
    "-p",
    "m328p",
    "-P",
    "gpio",
    "-i",
    "5",
]


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def read(path):
    return path.read_text().strip()


def write(path, value):
    path.write_text(str(value) + "\n")


def wait_for(test, why, timeout=3):
    deadline = time.monotonic() + timeout
    while not test():
        if time.monotonic() >= deadline:
            raise RuntimeError(why)
        time.sleep(0.1)


def check_bank(pin):
    base = pin // 32 * 32
    bank = GPIO / f"gpiochip{base}"
    if (
        not (bank / "label").exists()
        or read(bank / "label") != f"10000600.gpio-bank{base // 32}"
    ):
        raise RuntimeError(f"Missing Omega GPIO bank for pin {pin}")
    return bank


def gpio(args):
    if args.mode == "list":
        print("Free GPIOs:", *PINS)
        print("Dock ISP: SCK 15, MOSI 16, MISO 17, RESET 19 (active high)")
        print("PWM0 18 | UART0 console | UART1 Dock | UART2 header | SPI CS1 | I2C0")
        run("gpioinfo")
        return
    pin = args.pin
    check_bank(pin)
    directory = GPIO / f"gpio{pin}"
    owned = RUN / f"pin-{pin}"
    if args.mode == "get":
        if owned.exists() and directory.is_dir():
            print(read(directory / "value"))
            return
        import gpiod

        with gpiod.Chip(
            f"10000600.gpio-bank{pin // 32}", gpiod.Chip.OPEN_BY_LABEL
        ) as chip:
            line = chip.get_line(pin % 32)
            line.request(consumer="omega", type=gpiod.LINE_REQ_DIR_IN)
            try:
                print(line.get_value())
            finally:
                line.release()
        return
    if args.mode == "release":
        if owned.exists() and directory.is_dir():
            write(directory / "direction", "in")
            write(GPIO / "unexport", pin)
            owned.unlink()
        return
    if directory.exists() and not owned.exists():
        raise RuntimeError("GPIO already exported by another application")
    # The legacy kernel interface holds output levels across CLI invocations.
    # Direction 'high'/'low' requests the initial level in one operation.
    if not directory.is_dir():
        write(GPIO / "export", pin)
        owned.touch(mode=0o600)
        wait_for(lambda: (directory / "direction").exists(), "GPIO export failed")
    write(directory / "direction", "high" if args.value else "low")


def pwm(args):
    chips = [p for p in PWM.glob("pwmchip*") if "10005000.pwm" in str(p.resolve())]
    if len(chips) != 1:
        raise RuntimeError("Missing MT7628 PWM controller")
    chip = chips[0]
    channel = chip / "pwm0"
    owner = RUN / "pwm0"
    if channel.exists() and not owner.exists():
        raise RuntimeError("PWM0 already exported by another application")
    if args.mode == "off":
        if channel.is_dir():
            write(channel / "enable", 0)
            write(chip / "unexport", 0)
            owner.unlink(missing_ok=True)
        return
    if not 10 <= args.hz <= 1000000 or not 0 <= args.percent <= 100:
        raise ValueError("Expected 10..1000000 Hz, duty 0..100 percent")
    if not channel.exists():
        write(chip / "export", 0)
        owner.touch(mode=0o600)
        wait_for(lambda: (channel / "enable").exists(), "PWM export failed")
    period = 1000000000 // args.hz
    if read(channel / "enable") != "0":
        write(channel / "enable", 0)
    if int(read(channel / "duty_cycle")):
        write(channel / "duty_cycle", 0)
    write(channel / "period", period)
    write(channel / "duty_cycle", period * args.percent // 100)
    write(channel / "enable", 1)


def led(args):
    if args.mode in ("on", "off"):
        write(LED / "trigger", "none")
        write(LED / "brightness", int(args.mode == "on"))
    else:
        write(LED / "trigger", args.mode)


def arduino(args):
    if args.mode == "serial":
        if not 300 <= args.baud <= 1000000:
            raise ValueError("UART speed out of range")
        os.execlp("picocom", "picocom", "-b", str(args.baud), "/dev/ttyS1")
    check_bank(19)
    if any((GPIO / f"gpio{pin}").exists() for pin in ISP):
        raise RuntimeError("Dock ISP pins are in use")
    if args.mode == "reset":
        import gpiod

        with gpiod.Chip("10000600.gpio-bank0", gpiod.Chip.OPEN_BY_LABEL) as chip:
            line = chip.get_line(19)
            line.request(
                consumer="omega-reset", type=gpiod.LINE_REQ_DIR_OUT, default_val=0
            )
            try:
                line.set_value(1)
                time.sleep(0.1)
            finally:
                line.set_value(0)
                line.release()
        return
    if args.mode == "signature":
        run(*AVR, "-n", "-U", "signature:r:-:h")
        return
    path = args.file.resolve()
    if ":" in str(path):
        raise ValueError("Use a path without a colon")
    if args.mode == "backup":
        with path.open("xb") as out:
            run(*AVR, "-n", "-U", "flash:r:-:i", stdout=out)
        return
    if not path.is_file():
        raise ValueError("Missing Intel HEX file")
    if args.mode == "verify":
        run(*AVR, "-n", "-U", f"flash:v:{path}:i")
        return
    if not args.erase_and_write:
        raise ValueError(
            "ISP programming erases flash including any bootloader and may erase "
            "EEPROM. Back up first. Explicit --erase-and-write required."
        )
    run(*AVR, "-U", f"flash:w:{path}:i")


def password_key(ssid, from_stdin):
    if not re.fullmatch(r"[A-Za-z0-9_. -]{1,32}", ssid) or not ssid.strip():
        raise ValueError(
            "Use a 1..32 character SSID with letters, numbers, spaces, . _ -"
        )
    if from_stdin and sys.stdin.isatty():
        raise ValueError("Use a pipe for --password-stdin or use the hidden prompt")
    value = (
        sys.stdin.readline().rstrip("\r\n")
        if from_stdin
        else getpass.getpass("WPA2 passphrase: ")
    )
    if not re.fullmatch(r"[ -~]{8,63}", value):
        raise ValueError("A WPA2 passphrase must have 8..63 printable ASCII characters")
    return hashlib.pbkdf2_hmac("sha1", value.encode(), ssid.encode(), 4096, 32).hex()


def config(name, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=RUN, delete=False) as handle:
        handle.write(data)
    path = RUN / name
    os.replace(handle.name, path)
    return str(path)


def daemon_pid(name):
    path = RUN / (name + ".pid")
    if not path.is_file():
        return None
    pid = int(read(path))
    exe = Path(f"/proc/{pid}/exe")
    if pid > 1 and exe.exists() and exe.resolve().name == name:
        return pid
    return None


def stop(name):
    pid = daemon_pid(name)
    if pid is not None:
        os.kill(pid, signal.SIGTERM)
        wait_for(lambda: daemon_pid(name) is None, name + " still running", 8)
    (RUN / (name + ".pid")).unlink(missing_ok=True)
    (RUN / (name + ".conf")).unlink(missing_ok=True)


def connected_channel():
    output = subprocess.run(
        ["iw", "dev", "wlan0", "link"], capture_output=True, text=True, check=False
    )
    match = re.search(r"freq:\s*(\d+)", output.stdout)
    if not match:
        return None
    return (int(match[1]) - 2407) // 5


def down_ap():
    if not (RUN / "ap").exists():
        return
    stop("dnsmasq")
    stop("hostapd")
    if Path("/sys/class/net/ap0").exists():
        run("iw", "dev", "ap0", "del")
    (RUN / "ap").unlink()


def down_client():
    if not (RUN / "station").exists():
        return
    stop("dhclient")
    stop("wpa_supplicant")
    run("ip", "-4", "addr", "flush", "dev", "wlan0", "scope", "global")
    run("ip", "link", "set", "wlan0", "down")
    (RUN / "station").unlink()


def start_ap(args, key):
    channel = connected_channel() or args.channel
    if not 1 <= channel <= 11:
        raise ValueError("Use a compatible access point on channel 1..11")
    if (RUN / "ap").exists() or Path("/sys/class/net/ap0").exists():
        raise RuntimeError("ap0 already exists")
    run("iw", "dev", "wlan0", "interface", "add", "ap0", "type", "__ap")
    (RUN / "ap").touch()
    try:
        conf = config(
            "hostapd.conf",
            f"""interface=ap0
driver=nl80211
ctrl_interface=/run/omegapi/hostapd
ssid2={args.ssid.encode().hex()}
hw_mode=g
channel={channel}
wmm_enabled=1
ieee80211n=1
auth_algs=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_psk={key}
ap_isolate=1
""",
        )
        run("hostapd", "-B", "-P", str(RUN / "hostapd.pid"), conf)
        run("ip", "addr", "add", "192.168.77.1/24", "dev", "ap0")
        run(
            "dnsmasq",
            "--conf-file=/dev/null",
            "--port=0",
            "--interface=ap0",
            "--bind-interfaces",
            "--except-interface=lo",
            "--dhcp-range=192.168.77.20,192.168.77.90,255.255.255.0,1h",
            "--dhcp-option=3",
            "--dhcp-option=6",
            "--dhcp-leasefile=/run/omegapi/leases",
            "--pid-file=/run/omegapi/dnsmasq.pid",
        )
        wait_for(lambda: daemon_pid("dnsmasq") and daemon_pid("hostapd"), "AP failed")
        print(
            f"WPA2 access point ready on channel {channel}, 192.168.77.1/24, DHCP, local only"
        )
    except BaseException:
        down_ap()
        raise


def start_client(args, key):
    iface = Path("/sys/class/net/wlan0")
    if (RUN / "station").exists() or connected_channel() or (RUN / "ap").exists():
        raise RuntimeError("Stop current Wi-Fi sessions first")
    if not iface.exists():
        raise RuntimeError("No wlan0")
    (RUN / "station").touch()
    try:
        conf = config(
            "wpa_supplicant.conf",
            f"""ctrl_interface=/run/omegapi/supplicant
update_config=0
network={{
    ssid={args.ssid.encode().hex()}
    psk={key}
    proto=RSN
    key_mgmt=WPA-PSK
    pairwise=CCMP
    scan_ssid=1
}}
""",
        )
        run(
            "wpa_supplicant",
            "-B",
            "-P",
            str(RUN / "wpa_supplicant.pid"),
            "-i",
            "wlan0",
            "-D",
            "nl80211",
            "-c",
            conf,
        )
        wait_for(connected_channel, "No WPA2 association within 40 seconds", 40)
        if not args.no_dhcp:
            run(
                "dhclient",
                "-4",
                "-1",
                "-pf",
                str(RUN / "dhclient.pid"),
                "-lf",
                str(RUN / "dhclient.leases"),
                "wlan0",
                timeout=90,
            )
        run("ip", "-brief", "address", "show", "wlan0")
    except BaseException:
        down_client()
        raise


def wifi(args):
    if args.mode == "status":
        run("iw", "dev")
        run("iw", "dev", "wlan0", "link")
        return
    if args.mode == "ap-stop":
        down_ap()
    elif args.mode == "disconnect":
        down_ap()
        down_client()
    else:
        key = password_key(args.ssid, args.password_stdin)
        if args.mode == "ap":
            start_ap(args, key)
        else:
            start_client(args, key)


def status(args):
    checks = {
        "GPIO": "/dev/gpiochip0",
        "I2C": "/dev/i2c-0",
        "SPI CS1": "/dev/spidev0.1",
        "Dock UART": "/dev/ttyS1",
        "UART2": "/dev/ttyS2",
        "PWM": "/sys/class/pwm/pwmchip*",
        "System LED": str(LED),
        "Button": "/dev/input/event*",
        "Watchdog": "/dev/watchdog0",
        "Wi-Fi": "/sys/class/net/wlan0",
        "Ethernet": "/sys/class/net/lan0",
        "SD": "/dev/mmcblk0p1",
        "USB": "/sys/bus/usb/devices/usb*",
    }
    missing = []
    for name, path in checks.items():
        found = list(Path("/").glob(path.lstrip("/")))
        print(f"{name:12}", " ".join(str(p) for p in found) if found else "unavailable")
        if not found:
            missing.append(name)
    if args.require_all and missing:
        raise RuntimeError("Missing devices: " + ", ".join(missing))


def parser():
    root = argparse.ArgumentParser(prog="omega", description=__doc__)
    commands = root.add_subparsers(required=True)

    def group(name, func):
        sub = commands.add_parser(name)
        sub.set_defaults(func=func)
        return sub.add_subparsers(dest="mode", required=True)

    main = commands.add_parser("status")
    main.add_argument("--require-all", action="store_true")
    main.set_defaults(func=status)
    pins = group("gpio", gpio)
    pins.add_parser("list")
    for action in ["get", "set", "release"]:
        pin = pins.add_parser(action)
        pin.add_argument("pin", type=int, choices=PINS)
        if action == "set":
            pin.add_argument("value", type=int, choices=(0, 1))
    light = commands.add_parser("led")
    light.set_defaults(func=led)
    light.add_argument("mode", choices=("on", "off", "timer", "heartbeat"))
    pulse = group("pwm", pwm)
    pulse.add_parser("off")
    duty = pulse.add_parser("set")
    duty.add_argument("hz", type=int)
    duty.add_argument("percent", type=int)
    dock = group("arduino", arduino)
    dock.add_parser("signature", help="Read the chip signature (resets MCU, no write)")
    dock.add_parser("reset")
    dock.add_parser("serial").add_argument("baud", type=int, nargs="?", default=115200)
    for mode in ("backup", "verify", "flash"):
        item = dock.add_parser(mode)
        item.add_argument("file", type=Path)
        if mode == "flash":
            item.add_argument("--erase-and-write", action="store_true")
    radio = group("wifi", wifi)
    for mode in ("connect", "ap"):
        item = radio.add_parser(mode)
        item.add_argument("ssid")
        item.add_argument("--password-stdin", action="store_true")
        if mode == "ap":
            item.add_argument("--channel", type=int, choices=range(1, 12), default=6)
        else:
            item.add_argument("--no-dhcp", action="store_true")
    for mode in ("status", "ap-stop", "disconnect"):
        radio.add_parser(mode)
    return root


def main():
    args = parser().parse_args()
    if os.geteuid():
        sys.exit("Run omega as root")
    os.umask(0o077)
    RUN.mkdir(mode=0o700, exist_ok=True)
    if args.func is arduino and args.mode == "serial":
        arduino(args)
    with (RUN / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        args.func(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"omega: {error}")
