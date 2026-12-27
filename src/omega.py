#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Omega2 hardware controls for Debian Bookworm. No pin writes during import."""

import argparse
import fcntl
import getpass
import hashlib
import json
import os
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import omega_network

RUN = Path("/run/omegapi")
ORIGIN = Path("/run/omega-origin")
PROFILES = Path("/etc/omegapi")
WLAN = Path("/sys/class/net/wlan0")
SSH_START = Path("/usr/local/sbin/omega-ssh")
MDNS = Path("/usr/local/sbin/omega-mdns")
ROLES = ("station", "ap")
GPIO = Path("/sys/class/gpio")
PWM = Path("/sys/class/pwm")
LED = Path("/sys/class/leds/amber:system")
ONEWIRE = Path("/sys/kernel/omegapi_w1/gpio")
SOFTPWM = Path("/usr/local/sbin/omega-softpwm")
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


MUX = Path("/sys/bus/platform/devices")
MUX_MODES = {"pwm0": ("pwm", "gpio"), "uart2": ("uart", "gpio", "pwm23")}
# An explicit mux change is always required before a shared pad can be driven.
SHARED = {18: "pwm0", 20: "uart2", 21: "uart2"}
PWM_PADS = {0: 18, 2: 20, 3: 21}


def mux_file(group):
    return MUX / ("omega-mux-" + group) / "mode"


def mux_mode(group):
    mode = read(mux_file(group))
    if mode not in MUX_MODES[group]:
        raise RuntimeError(f"Unexpected {group} mode")
    return mode


def pwm_chip():
    chips = [p for p in PWM.glob("pwmchip*") if "10005000.pwm" in str(p.resolve())]
    if len(chips) != 1:
        raise RuntimeError("Missing MT7628 PWM controller")
    return chips[0]


def mux(args):
    if args.mode == "get":
        for group in [args.group] if args.group else MUX_MODES:
            current = mux_mode(group)
            print(
                "Group",
                group,
                "-",
                *(
                    f"[{mode}]" if current == mode else mode
                    for mode in MUX_MODES[group]
                ),
            )
        return
    group = args.group
    if args.function not in MUX_MODES[group]:
        raise ValueError(f"{group} supports {', '.join(MUX_MODES[group])}")
    if mux_mode(group) == args.function:
        return
    if group == "uart2":
        users = subprocess.run(["fuser", "/dev/ttyS2"], check=False, **QUIET)
        if users.returncode != 1:
            raise RuntimeError("Close UART2 before switching its pins")
    for channel, pin in PWM_PADS.items():
        if SHARED[pin] != group:
            continue
        if (GPIO / f"gpio{pin}").exists() or (pwm_chip() / f"pwm{channel}").exists():
            raise RuntimeError(f"Release GPIO{pin} and PWM{channel} before switching")
    write(mux_file(group), args.function)
    if mux_mode(group) != args.function:
        raise RuntimeError("Pin controller did not apply the requested mode")


def pin_info(pin, directory, direction):
    if directory.is_dir():
        return read(directory / ("direction" if direction else "value"))
    import gpiod

    with gpiod.Chip(f"10000600.gpio-bank{pin // 32}", gpiod.Chip.OPEN_BY_LABEL) as chip:
        line = chip.get_line(pin % 32)
        if direction:
            return "out" if line.direction() == gpiod.Line.DIRECTION_OUTPUT else "in"
        line.request(consumer="omega", type=gpiod.LINE_REQ_DIR_AS_IS)
        try:
            return str(line.get_value())
        finally:
            line.release()


def stop_soft_pwm(pin):
    """Unlink the run marker and wait for the worker to release its value fd."""
    marker = RUN / f"soft-pwm-{pin}"
    if not marker.is_file():
        return
    with marker.open("rb") as control:
        marker.unlink()

        def stopped():
            try:
                fcntl.flock(control, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except BlockingIOError:
                return False

        wait_for(stopped, "PWM worker did not stop")


def soft_pwm(args):
    if args.pin not in PINS or not 1 <= args.hz <= 1000 or not 0 <= args.percent <= 100:
        raise ValueError("Use a general GPIO, 1–1000 Hz and 0–100 percent")
    if args.percent in (0, 100):
        gpio(
            argparse.Namespace(mode="set", pin=args.pin, value=int(args.percent == 100))
        )
        return
    if min(args.percent, 100 - args.percent) * 100 < args.hz:
        raise ValueError(
            "Software PWM requires both pulses to be at least 100 microseconds"
        )
    if not SOFTPWM.is_file():
        raise RuntimeError("Missing software PWM helper")
    pin = args.pin
    marker = RUN / f"soft-pwm-{pin}"
    gpio(argparse.Namespace(mode="set", pin=pin, value=0))
    worker = None
    try:
        with (
            marker.open("xb") as control,
            (GPIO / f"gpio{pin}" / "value").open("wb", buffering=0) as value,
        ):
            fcntl.flock(control, fcntl.LOCK_EX)
            worker = subprocess.Popen(
                [
                    str(SOFTPWM),
                    str(value.fileno()),
                    str(control.fileno()),
                    str(args.hz),
                    str(args.percent),
                ],
                pass_fds=(value.fileno(), control.fileno()),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            with worker.stdout as ready:
                if not select.select([ready], [], [], 4)[0] or ready.read(1) != b"1":
                    raise RuntimeError("Could not start software PWM")
    except BaseException:
        marker.unlink(missing_ok=True)
        if worker is not None:
            worker.terminate()
            worker.wait(timeout=3)
        gpio(argparse.Namespace(mode="release", pin=pin))
        raise
    print(f"Software PWM on GPIO{pin}: {args.hz} Hz, {args.percent}%")


def gpio(args, quiet=False):
    if args.mode == "list":
        print("General GPIOs:", *PINS)
        print("Dock ISP: SCK 15, MOSI 16, MISO 17, RESET 19 (active high)")
        print("UART0 console | UART1 Dock | SPI CS1 | I2C0")
        for group in MUX_MODES:
            if mux_file(group).is_file():
                print(group, mux_mode(group))
        run("gpioinfo")
        return
    pin = args.pin
    check_bank(pin)
    if pin in SHARED and mux_mode(SHARED[pin]) != "gpio":
        raise RuntimeError(f"Select 'omega mux set {SHARED[pin]} gpio' first")
    directory = GPIO / f"gpio{pin}"
    owned = RUN / f"pin-{pin}"
    if args.mode in ("get", "direction"):
        value = pin_info(pin, directory, args.mode == "direction")
        command = getattr(args, "command", "")
        if args.mode == "direction":
            value = {"in": "input", "out": "output"}[value]
            if command == "fast-gpio":
                value = f"> Get direction GPIO{pin}: {value}"
        elif command == "gpioctl":
            value = f"Pin {pin} is " + ("HIGH" if value == "1" else "LOW")
        elif command == "fast-gpio":
            value = f"> Read GPIO{pin}: {value}"
        if not quiet:
            print(value)
        return value
    stop_soft_pwm(pin)
    if args.mode == "release":
        if owned.exists() and directory.is_dir():
            write(directory / "direction", "in")
            write(GPIO / "unexport", pin)
            owned.unlink()
        return
    if directory.exists() and not owned.exists():
        raise RuntimeError("GPIO already exported by another application")
    if not directory.is_dir():
        write(GPIO / "export", pin)
        owned.touch(mode=0o600)
        wait_for(lambda: (directory / "direction").exists(), "GPIO export failed")
    # Request the initial output level in the direction transaction.
    if args.mode == "input":
        write(directory / "direction", "in")
    else:
        write(directory / "direction", "high" if args.value else "low")


def pwm(args):
    number = args.channel
    group = SHARED[PWM_PADS[number]]
    mode = "pwm" if number == 0 else "pwm23"
    if args.mode == "set" and mux_mode(group) != mode:
        raise RuntimeError(f"Select 'omega mux set {group} {mode}' first")
    chip = pwm_chip()
    channel = chip / f"pwm{number}"
    owner = RUN / f"pwm{number}"
    if channel.exists() and not owner.exists():
        raise RuntimeError(f"PWM{number} already exported by another application")
    if args.mode == "off":
        if channel.is_dir():
            write(channel / "enable", 0)
            write(chip / "unexport", number)
            owner.unlink(missing_ok=True)
        return
    if not 10 <= args.hz <= 1000000 or not 0 <= args.percent <= 100:
        raise ValueError("Expected 10..1000000 Hz, duty 0..100 percent")
    if not channel.exists():
        write(chip / "export", number)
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


MORSE = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    (".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. "
     "--.- .-. ... - ..- ...- .-- -..- -.-- --.. "
     "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.").split(),
))


def morse_pattern(message):
    """Return (brightness, units), with 1, 3 and 7 unit gaps."""
    if not re.fullmatch(r"[A-Za-z0-9 ]{1,48}", message) or not message.strip():
        raise ValueError("Enter 1–48 ASCII letters, numbers or spaces")
    steps = []
    for word_index, word in enumerate(message.upper().split()):
        if word_index:
            steps.append((0, 7))
        for index, letter in enumerate(word):
            if index:
                steps.append((0, 3))
            for position, symbol in enumerate(MORSE[letter]):
                if position:
                    steps.append((0, 1))
                steps.append((1, 3 if symbol == "-" else 1))
    return steps


def led(args):
    if args.mode in ("on", "off"):
        write(LED / "trigger", "none")
        write(LED / "brightness", int(args.mode == "on"))
    elif args.mode == "timer":
        if not all(1 <= delay <= 60000 for delay in (args.on_ms, args.off_ms)):
            raise ValueError("Choose LED delays of 1–60000 ms")
        write(LED / "trigger", "timer")
        write(LED / "delay_on", args.on_ms)
        write(LED / "delay_off", args.off_ms)
    elif args.mode == "morse":
        steps = morse_pattern(args.message)
        if not 40 <= args.unit_ms <= 500 or sum(n for _, n in steps) * args.unit_ms > 30000:
            raise ValueError("Use a 40–500 ms unit and up to 30 seconds of Morse")
        # Remember both the trigger and its settings. Always finish a manual
        # sequence in the state the caller found, including after Ctrl+C.
        match = re.search(r"\[([\w-]+)\]", read(LED / "trigger"))
        if not match:
            raise RuntimeError("Cannot determine the current LED trigger")
        trigger = match[1]
        settings = {}
        if trigger == "timer":
            settings = {key: read(LED / key) for key in ("delay_on", "delay_off")}
        elif trigger == "none":
            settings = {"brightness": read(LED / "brightness")}
        elif trigger not in ("default-on", "heartbeat"):
            raise RuntimeError("Select a manual, heartbeat or timer LED mode first")
        write(LED / "trigger", "none")
        try:
            for level, units in steps:
                write(LED / "brightness", level)
                time.sleep(units * args.unit_ms / 1000)
        finally:
            write(LED / "brightness", 0)
            write(LED / "trigger", trigger)
            for key, value in settings.items():
                write(LED / key, value)
    else:
        write(LED / "trigger", args.mode)


def onewire(args):
    """Attach a single w1-gpio master to a free general-purpose line."""
    if not ONEWIRE.is_file():
        raise RuntimeError("A matching OmegaPI 1-Wire kernel is required")
    current = read(ONEWIRE)
    if args.mode == "status":
        print(current)
        return
    if args.mode == "off":
        value = "off"
    else:
        if args.pin not in PINS:
            raise ValueError("Choose a general-purpose GPIO")
        check_bank(args.pin)
        value = str(args.pin)
        if current not in ("off", value):
            raise RuntimeError("Run omega w1 off before selecting another GPIO")
        if (GPIO / f"gpio{args.pin}").exists():
            raise RuntimeError("This GPIO is already exported")
    if current != value:
        write(ONEWIRE, value)
    if read(ONEWIRE) != value:
        raise RuntimeError("Cannot change 1-Wire master")
    print(value)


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


def check_ssid(ssid):
    if (
        not isinstance(ssid, str)
        or not ssid.isprintable()
        or len(ssid.encode("utf-8")) > 32
        or not ssid.strip()
    ):
        raise ValueError(
            "Use a printable Wi-Fi name of 1 to 32 UTF-8 bytes"
        )


def wpa_key(ssid, value):
    check_ssid(ssid)
    if not re.fullmatch(r"[ -~]{8,63}", value):
        raise ValueError("A WPA2 passphrase must have 8..63 printable ASCII characters")
    return hashlib.pbkdf2_hmac("sha1", value.encode(), ssid.encode(), 4096, 32).hex()


def password_key(ssid, from_stdin):
    check_ssid(ssid)
    if from_stdin and sys.stdin.isatty():
        raise ValueError("Use a pipe for --password-stdin or use the hidden prompt")
    value = (
        sys.stdin.readline().rstrip("\r\n")
        if from_stdin
        else getpass.getpass("WPA2 passphrase: ")
    )
    return wpa_key(ssid, value)


def default_ssid():
    mac = read(WLAN / "address")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", mac):
        raise ValueError("Invalid wlan0 MAC address")
    return "Omega-" + mac.replace(":", "")[-4:].upper()


def boot_wifi():
    """Install the default AP once. Respect a later forget."""
    wait_for(lambda: (WLAN / "address").exists(), "No wlan0", 20)
    if "Debian ext4 persistent root" in read(ORIGIN).splitlines():
        check_storage(create=True)
        settings = omega_network.preferences(sys.modules[__name__])
        if omega_network.LED_TRIGGER in settings and LED.exists():
            mode = omega_network.LED_MODES[settings[omega_network.LED_TRIGGER]]
            try:
                led(arguments("omega", ["led", mode]))
            except (OSError, RuntimeError) as error:
                print("Cannot restore system LED:", error, file=sys.stderr)
        # Record that the default was installed independently of the AP
        # file. Removing a saved AP must not bring the public key back.
        done = PROFILES / "initialized"
        if not done.exists():
            if not any(profile_path(role).exists() for role in ROLES):
                name = default_ssid()
                save_profile(
                    "ap", argparse.Namespace(ssid=name, channel=6), wpa_key(name, "12345678")
                )
            done.touch(mode=0o600)
        saved_wifi(argparse.Namespace(mode="restore"))
    else:
        name = default_ssid()
        start_ap(argparse.Namespace(ssid=name, channel=6), wpa_key(name, "12345678"))


def config(name, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=RUN, delete=False) as handle:
        handle.write(data)
    path = RUN / name
    os.replace(handle.name, path)
    return str(path)


def check_storage(create=False):
    if (
        not ORIGIN.is_file()
        or "Debian ext4 persistent root" not in read(ORIGIN).splitlines()
    ):
        raise RuntimeError("Saving Wi-Fi requires the separate persistent root")
    if create:
        PROFILES.mkdir(mode=0o700, exist_ok=True)
    if PROFILES.exists() or PROFILES.is_symlink():
        info = PROFILES.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700
        ):
            raise RuntimeError("Expected a private 0700 Wi-Fi profile directory")


def profile_path(role):
    if role not in ROLES:
        raise ValueError("Unknown Wi-Fi role")
    return PROFILES / (role + ".json")


def parse_profile(role, data):
    setting = {"ap": "channel", "station": "no_dhcp"}[role]
    extras = {"disabled"} if role == "station" else {"hidden"}
    optional = extras | ({"address"} if role == "ap" else set())
    if not isinstance(data, dict) or set(data) - optional != {"key", "ssid", setting}:
        raise ValueError("Invalid Wi-Fi profile")
    for flag in extras:
        if flag in data and type(data[flag]) is not bool:
            raise ValueError("Expected a boolean Wi-Fi setting")
    key = data["key"]
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Invalid saved WPA2 key")
    check_ssid(data["ssid"])
    value = data[setting]
    if role == "ap":
        if type(value) is not int or not 1 <= value <= 11:
            raise ValueError("Invalid saved AP channel")
    elif not isinstance(value, bool):
        raise ValueError("Invalid saved DHCP preference")
    flags = {k: True for k in extras if data.get(k)}
    if role == "ap" and "address" in data:
        flags["address"] = omega_network.ap_address(data["address"])
    return argparse.Namespace(ssid=data["ssid"], **{setting: value}, **flags), key


def save_profile(role, args, key):
    setting = {"ap": "channel", "station": "no_dhcp"}[role]
    data = {"ssid": args.ssid, "key": key, setting: getattr(args, setting)}
    flag = "disabled" if role == "station" else "hidden"
    if getattr(args,flag,False):
        data[flag] = True
    if role == "ap" and getattr(args, "address", omega_network.DEFAULT_AP) != omega_network.DEFAULT_AP:
        data["address"] = args.address
    parse_profile(role, data)
    check_storage(create=True)
    path = profile_path(role)
    with tempfile.NamedTemporaryFile(mode="w", dir=PROFILES, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    print(f"Saved {role} for future persistent boots")


def profile_data(role):
    path = profile_path(role)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_size > (4096 if role == "station" else 1024)
        ):
            raise ValueError("Expected a private 0600 Wi-Fi profile")
        return json.load(stream)


def load_profile(role):
    values = omega_network.profiles(sys.modules[__name__], role)
    return values[0] if values else None


def saved_wifi(args):
    check_storage()
    if args.mode == "forget":
        for role in ROLES:
            if args.role in ("all", role):
                profile_path(role).unlink(missing_ok=True)
        print("Removed saved selection. Use disconnect to stop active sessions.")
        return
    # Validate both before starting either. Start the station first so the
    # AP follows its channel on this single-radio board.
    profiles = {role: load_profile(role) for role in ROLES}
    if args.mode == "profiles":
        for role, profile in profiles.items():
            print(role, "saved" if profile else "disabled")
        return
    if not any(profiles.values()):
        return
    if any((RUN / role).exists() for role in ROLES):
        raise RuntimeError("Stop current Wi-Fi sessions first")
    wait_for(lambda: Path("/sys/class/net/wlan0").exists(), "No wlan0", 15)
    hw = sys.modules[__name__]
    omega_network.restore(hw, omega_network.profiles(hw, "station"), profiles["ap"])


def running(name, pid):
    # A daemon may drop its pidfile before closing its radio interface.
    if name in ("dnsmasq-lan", "dhclient-lan"):
        name = name.removesuffix("-lan")
    try:
        return pid > 1 and Path(os.readlink(f"/proc/{pid}/exe")).name == name
    except (FileNotFoundError, ProcessLookupError):
        return False


def daemon_pid(name):
    try:
        value = read(RUN / (name + ".pid"))
    except FileNotFoundError:
        return None
    if not value:
        return None
    pid = int(value)
    return pid if running(name, pid) else None


def stop(name):
    pid = daemon_pid(name)
    if pid is not None:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        wait_for(lambda: not running(name, pid), name + " still running", 8)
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
    hw = sys.modules[__name__]
    if omega_network.wired_mode(hw) in ("router", "bridge"):
        omega_network.stop_wired(hw, refresh=False)
    if not (RUN / "ap").exists():
        return
    if MDNS.exists():
        subprocess.run([str(MDNS), "stop"], timeout=12)
    web = Path("/usr/local/sbin/omega-web")
    if web.exists():
        run(str(web), "stop")
    stop("sshd")
    stop("dnsmasq")
    omega_network.stop_sharing(sys.modules[__name__])
    stop("hostapd")
    interface = Path("/sys/class/net/ap0")
    if interface.exists():
        try:
            run("iw", "dev", "ap0", "del")
        except subprocess.CalledProcessError:
            if interface.exists():
                raise
        wait_for(lambda: not interface.exists(), "ap0 is still present")
    (RUN / "ap").unlink()
    (RUN / "ap-ssid").unlink(missing_ok=True)
    (RUN / "ap-address").unlink(missing_ok=True)


def ap_passwd():
    """Change the live AP passphrase without typing a credential into a shell."""
    if not daemon_pid("hostapd") or not (RUN / "ap").is_file():
        raise RuntimeError("No active OmegaPI access point")
    name = (RUN / "ap-ssid").read_text().rstrip("\n")
    conf = (RUN / "hostapd.conf").read_text()
    channel = re.search(r"^channel=(\d+)$", conf, re.MULTILINE)
    if not channel or f"ssid2={name.encode().hex()}" not in conf.splitlines():
        raise RuntimeError("The active Wi-Fi configuration changed")
    key = password_key(name, False)
    if key != wpa_key(name, getpass.getpass("Repeat WPA2 passphrase: ")):
        raise ValueError("Passphrases do not match")
    updated, count = re.subn(
        r"^wpa_psk=[0-9a-f]{64}$", f"wpa_psk={key}", conf, flags=re.MULTILINE
    )
    if count != 1:
        raise RuntimeError("Invalid hostapd configuration")
    persistent = "Debian ext4 persistent root" in read(ORIGIN).splitlines()
    if persistent:
        check_storage(create=True)
    else:
        print("This RAM session will forget your Wi-Fi changes at reboot.")
    print(f"Reconnect to {name} with the new passphrase.", flush=True)
    # Restart the authenticator to replace all cached WPA state. The same
    # ap0, DHCP and SSH listeners stay in place across reassociation.
    def restart(data):
        stop("hostapd")
        path = config("hostapd.conf", data)
        run("hostapd", "-B", "-P", str(RUN / "hostapd.pid"), path, **QUIET)
        wait_for(lambda: daemon_pid("hostapd"), "AP restart failed", 8)
        run("ip", "addr", "replace", omega_network.active_address(sys.modules[__name__]) + "/24", "dev", "ap0")

    # The operator may be changing the passphrase from an SSH terminal.
    previous = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        try:
            restart(updated)
            if persistent:
                args = argparse.Namespace(ssid=name, channel=int(channel[1]),
                    address=omega_network.active_address(sys.modules[__name__]),
                    hidden="ignore_broadcast_ssid=1" in conf.splitlines())
                save_profile("ap", args, key)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            restart(conf)
            raise
    finally:
        signal.signal(signal.SIGHUP, previous)


def down_client():
    if not (RUN / "station").exists():
        return
    stop("dhclient")
    stop("wpa_supplicant")
    run("ip", "-4", "addr", "flush", "dev", "wlan0", "scope", "global")
    run("ip", "link", "set", "wlan0", "down")
    (RUN / "station").unlink()


def start_ap(args, key):
    address = omega_network.ap_address(getattr(args, "address", omega_network.DEFAULT_AP))
    wired = omega_network.wired_mode(sys.modules[__name__])
    if wired in ("bridge", "router") or (wired == "host" and address == str(omega_network.LAN[1])):
        raise RuntimeError("Run onion ethernet off before changing networks")
    channel = connected_channel() or args.channel
    if not 1 <= channel <= 11:
        raise ValueError("Use a compatible access point on channel 1..11")
    if (RUN / "ap").exists() or Path("/sys/class/net/ap0").exists():
        raise RuntimeError("ap0 already exists")
    run("iw", "dev", "wlan0", "interface", "add", "ap0", "type", "__ap")
    (RUN / "ap").touch()
    try:
        # mt76 can initially reuse the station address for new virtual APs.
        # Select a different AP address before hostapd starts, never mid-session.
        omega_network.unique_address(sys.modules[__name__], WLAN.parent / "ap0", WLAN)
        conf = config(
            "hostapd.conf",
            f"""interface=ap0
driver=nl80211
ctrl_interface=/run/omegapi/hostapd
ssid2={args.ssid.encode().hex()}
ignore_broadcast_ssid={int(getattr(args, "hidden", False))}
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
        run("ip", "addr", "add", address + "/24", "dev", "ap0")
        config("ap-address", address + "\n")
        wait_for(lambda: daemon_pid("hostapd"), "AP failed")
        shared = omega_network.start_services(sys.modules[__name__])
        config("ap-ssid", args.ssid + "\n")
        mode = "Internet sharing via wlan0" if shared else "local only"
        print(f"WPA2 AP {args.ssid} on channel {channel}, {address}/24, DHCP, {mode}")
    except BaseException:
        down_ap()
        raise
    # Preserve local Wi-Fi if key generation or sshd fails.
    if SSH_START.exists():
        run(str(SSH_START))
        wait_for(lambda: daemon_pid("sshd"), "SSH failed", 8)
        print(f"SSH ready: ssh root@{address}")
    # An optional console failure must not strand the serial or SSH user.
    web = Path("/usr/local/sbin/omega-web")
    if web.exists():
        hw = sys.modules[__name__]
        try:
            if omega_network.CONSOLE_INSTALL in omega_network.preferences(hw):
                omega_network.install_console(hw)
            else:
                run(str(web), "start", timeout=130)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print("Web console unavailable. Check /run/omega-web.log:", error, file=sys.stderr)
    if MDNS.exists():
        if subprocess.run([str(MDNS), "start"], timeout=12).returncode:
            print("Local name discovery unavailable", file=sys.stderr)
        else:
            print("Local name:", read(RUN / "mdns"))


def start_client(args, key):
    if omega_network.wired_mode(sys.modules[__name__]) != "off":
        raise RuntimeError("Run onion ethernet off before connecting to Wi-Fi")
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
        if connected_channel() not in range(1, 12):
            raise RuntimeError("Choose a 2.4 GHz network on channels 1..11")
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


def ethernet(args):
    data = omega_network.wired_command(sys.modules[__name__], args.mode, args.remember)
    if args.json:
        print(json.dumps(data))
    else:
        for name, value in data.items():
            print(name, value)


def wifi(args):
    if args.mode in ("manage", "scan", "reload"):
        return omega_network.command(sys.modules[__name__], args)
    if args.mode == "passwd":
        ap_passwd()
        return
    if args.mode == "boot":
        try:
            boot_wifi()
        finally:
            omega_network.restore_wired(sys.modules[__name__])
        return
    if args.mode in ("profiles", "restore", "forget"):
        saved_wifi(args)
        return
    if args.mode == "status":
        run("iw", "dev")
        run("iw", "dev", "wlan0", "link")
        address = omega_network.active_address(sys.modules[__name__])
        print(f"SSH: ssh root@{address}" if daemon_pid("sshd") else "SSH: stopped")
        uplink = "lan0" if omega_network.wired_mode(sys.modules[__name__]) == "router" else "wlan0"
        print("Internet sharing:", "via " + uplink if (RUN / "sharing.json").exists() else "off")
        return
    if args.mode == "ap-stop":
        down_ap()
    elif args.mode == "disconnect":
        down_ap()
        down_client()
    else:
        if args.save:
            check_storage()
        key = password_key(args.ssid, args.password_stdin)
        if args.mode == "ap":
            start_ap(args, key)
        else:
            start_client(args, key)
        if args.save:
            save_profile("ap" if args.mode == "ap" else "station", args, key)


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
    software = commands.add_parser("soft-pwm", help="Software PWM for indicator LEDs")
    software.set_defaults(func=soft_pwm)
    software.add_argument("pin",type=int,choices=PINS)
    software.add_argument("hz",type=int)
    software.add_argument("percent",type=int)
    pins.add_parser("list")
    for action in ["get", "set", "input", "direction", "release"]:
        pin = pins.add_parser(action)
        pin.add_argument("pin", type=int, choices=(*PINS, *SHARED))
        if action == "set":
            pin.add_argument("value", type=int, choices=(0, 1))
    light = group("led", led)
    for action in ("on", "off", "heartbeat"):
        light.add_parser(action)
    timer = light.add_parser("timer")
    timer.add_argument("--on-ms", type=int, default=500)
    timer.add_argument("--off-ms", type=int, default=500)
    morse = light.add_parser("morse", help="Blink a message once, then restore the LED")
    morse.add_argument("message")
    morse.add_argument("--unit-ms", type=int, default=150)
    wire = group("w1", onewire)
    wire.add_parser("status")
    wire.add_parser("off")
    wire.add_parser("attach").add_argument("pin", type=int, choices=PINS)
    groups = group("mux", mux)
    groups.add_parser("get").add_argument("group", nargs="?", choices=MUX_MODES)
    switch = groups.add_parser("set")
    switch.add_argument("group", choices=MUX_MODES)
    switch.add_argument("function")
    pulse = group("pwm", pwm)
    off = pulse.add_parser("off")
    duty = pulse.add_parser("set")
    for cmd in (off, duty):
        cmd.add_argument("--channel", type=int, choices=PWM_PADS, default=0)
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
    wired = commands.add_parser("ethernet", help="Configure lan0 for this session")
    wired.set_defaults(func=ethernet)
    wired.add_argument("mode", choices=("check", "off", *omega_network.WIRED))
    wired.add_argument("-j", "--json", action="store_true")
    wired.add_argument("--remember", action="store_true", help="Save on a Persistent card after a successful change")
    radio.add_parser("manage", help="Read a single configuration request from standard input")
    radio.add_parser("scan", help="Scan the local Wi-Fi network list")
    radio.add_parser("reload", help="Apply saved networks and restart Wi-Fi").add_argument("--allow-ap-stop", action="store_true")
    for mode in ("connect", "ap"):
        item = radio.add_parser(mode)
        item.add_argument("ssid")
        item.add_argument("--password-stdin", action="store_true")
        item.add_argument(
            "--save",
            action="store_true",
            help="Remember the last working profile for this role on a persistent root",
        )
        if mode == "ap":
            item.add_argument("--address", type=omega_network.ap_address, default=omega_network.DEFAULT_AP)
            item.add_argument("--channel", type=int, choices=range(1, 12), default=6)
            item.add_argument("--hidden", action="store_true", help="Hide the access point name in scans")
        else:
            item.add_argument("--no-dhcp", action="store_true")
    for mode in ("status", "ap-stop", "disconnect", "profiles", "restore", "boot", "passwd"):
        radio.add_parser(mode)
    radio.add_parser("forget").add_argument("role", choices=(*ROLES, "all"))
    return root


def arguments(program, argv):
    """Support common Onion command spellings without granting arbitrary pad access."""
    if program == "omega2-ctrl":
        if not argv or argv[0] != "gpiomux":
            raise ValueError("Usage: omega2-ctrl gpiomux get [group] | set group mode")
        argv = ["mux", *argv[1:]]
    elif program == "arduino-dock":
        argv = ["arduino", *argv]
    elif program in ("gpioctl", "fast-gpio"):
        forms = {
            "gpioctl": {
                "dirin": ("input",),
                "get": ("get",),
                "dirout": ("set", "0"),
                "dirout-low": ("set", "0"),
                "dirout-high": ("set", "1"),
                "set": ("set", "1"),
                "clear": ("set", "0"),
                "release": ("release",),
            },
            "fast-gpio": {
                "set-input": ("input",),
                "set-output": ("set", "0"),
                "get-direction": ("direction",),
                "read": ("get",),
                "release": ("release",),
            },
        }
        if program == "fast-gpio" and len(argv) == 3 and argv[0] == "set":
            argv = ["gpio", *argv]
        elif program == "fast-gpio" and len(argv) == 4 and argv[0] == "pwm":
            by_pad = {str(pin): channel for channel, pin in PWM_PADS.items()}
            if argv[1] in by_pad:
                argv = ["pwm", "set", *argv[2:], "--channel", str(by_pad[argv[1]])]
            elif argv[1] in {str(pin) for pin in PINS}:
                argv = ["soft-pwm", *argv[1:]]
            else:
                raise ValueError("Reserved or unavailable PWM pin")
        elif len(argv) == 2 and argv[0] in forms[program]:
            action, *value = forms[program][argv[0]]
            argv = ["gpio", action, argv[1], *value]
        else:
            raise ValueError(f"Unsupported {program} command. See omega gpio --help")
    args = parser().parse_args(argv)
    args.command = program
    return args


def main():
    args = arguments(Path(sys.argv[0]).name, sys.argv[1:])
    if os.geteuid():
        sys.exit("Run omega as root")
    os.umask(0o077)
    RUN.mkdir(mode=0o700, exist_ok=True)
    if args.func is arduino and args.mode == "serial":
        arduino(args)
    lock_name = {wifi: "wifi.lock", ethernet: "wifi.lock", led: "led.lock"}.get(args.func, "lock")
    with (RUN / lock_name).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        args.func(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"omega: {error}")
