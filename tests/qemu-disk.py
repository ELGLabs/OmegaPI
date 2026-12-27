#!/usr/bin/env python3
"""Check optional persistent-root selection with disposable virtual disks only."""

import hashlib
import os
from pathlib import Path
import secrets
import select
import shutil
import subprocess
import sys
import struct
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from guest_login import login

BUILD = Path("build")
NEW_LOGIN = bool(any(
    row.startswith(("openssh-server:", "openssh-server\t"))
    for row in Path("out/packages.tsv").read_text().splitlines()
))
IMAGE_ID = Path("out/rootfs.sha256").read_text().split()[0][:16]
NAME = "debian12-" + IMAGE_ID + ".sqfs"
DIR = BUILD / ("disk-" + IMAGE_ID + "-USB")


def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for part in iter(lambda: stream.read(1 << 20), b""):
            h.update(part)
        return h.hexdigest()


def carrier(temp, selector):
    files = temp / "files" / "omegapi-bookworm"
    files.mkdir(parents=True, exist_ok=True)
    shutil.copyfile("out/debian12-mipsel.sqfs", files / NAME)
    (files / (NAME + ".root")).write_text(selector)
    target = temp / "card.ext4"
    with target.open("wb") as disk:
        disk.truncate(160 << 20)
    subprocess.run(
        ["mkfs.ext4", "-q", "-F", "-m0", "-d", files.parent, target], check=True
    )
    return target


def usb_drive(temp):
    """A small disposable partition, independent of the IDE carrier and root."""
    source = temp / "usb"
    source.mkdir()
    (source / "note.txt").write_text("OmegaPI USB data\n")
    part = temp / "usb.ext4"
    with part.open("xb") as file:
        file.truncate(24 << 20)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-m0", "-d", source, part], check=True)
    drive = temp / "usb.img"
    mbr = bytearray(512)
    mbr[450] = 0x83
    struct.pack_into("<II", mbr, 454, 2048, part.stat().st_size // 512)
    mbr[510:] = b"\x55\xaa"
    with drive.open("xb") as disk, part.open("rb") as fs:
        disk.write(mbr)
        disk.seek(2048 * 512)
        shutil.copyfileobj(fs, disk)
    return drive


def boot(card, writable, attempt, key, *, whole_card=False, usb=None):
    cmd = [
        "qemu-system-mipsel",
        "-M",
        "malta",
        "-cpu",
        "24KEc",
        "-m",
        "128M",
        "-smp",
        "1",
        "-no-reboot",
        "-vga",
        "none",
        "-nographic",
        "-monitor",
        "none",
        "-nic",
        "none",
        "-kernel",
        "build/vmlinux-malta",
        "-initrd",
        "build/card-initrd.gz" if whole_card else "build/radio-initrd.gz",
        "-append",
        "console=ttyS0,115200n8 panic=5 rdinit=/init",
    ]
    if whole_card:
        cmd += ["-drive", f"file={card},format=raw,if=ide,index=0"]
    else:
        cmd += [
            "-drive", f"file={card},format=raw,if=ide,index=0,snapshot=on",
            "-drive", f"file={writable},format=raw,if=ide,index=1",
        ]
    if usb:
        cmd += [
            "-device", "usb-ehci,id=usb",
            "-drive", f"file={usb},format=raw,if=none,id=stick",
            "-device", "usb-storage,bus=usb.0,drive=stick",
        ]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as guest:
        buf = bytearray()
        start = 0
        # Boot and first login have a separate budget from the many
        # sequential network and persistence checks on a shared runner.
        boot_deadline = time.monotonic() + 300
        check_number = 0

        def expect(marker, *, deadline=boot_deadline):
            nonlocal start
            print(attempt, "Waiting for", marker, flush=True)
            while marker not in buf[start:]:
                if time.monotonic() >= deadline:
                    phase = (
                        f"check {check_number}" if check_number else "boot and login"
                    )
                    raise TimeoutError(
                        f"{attempt}: {phase} timed out waiting for {marker!r}"
                    )
                if b"CHECK-FAILED\r" in buf[start:]:
                    raise RuntimeError(f"{attempt}: guest check {check_number} failed")
                if b"Kernel panic" in buf or b"OMEGAPI-ERROR" in buf:
                    raise RuntimeError(
                        f"Unexpected boot during {attempt}, awaiting {marker!r}"
                    )
                if not select.select([guest.stdout], [], [], 1)[0]:
                    continue
                chunk = os.read(guest.stdout.fileno(), 8192)
                if not chunk:
                    raise EOFError(f"Guest ended during {attempt}")
                buf.extend(chunk)
                if b"OMEGAPI-CHECK-END" not in buf:
                    (BUILD / f"disk-{attempt}.log").write_bytes(buf)
                if (
                    b"Login incorrect" in buf
                    or b"Authentication token manipulation error" in buf
                ):
                    raise RuntimeError(f"Guest setup failed during {attempt}")
            start = buf.index(marker, start) + len(marker)

        def send(line):
            guest.stdin.write(line + b"\r")
            guest.stdin.flush()

        def check(command):
            nonlocal check_number
            check_number += 1
            send(b"(" + command + b") && echo CHECK-'OK' || echo CHECK-'FAILED'")
            expect(b"CHECK-OK\r", deadline=time.monotonic() + 180)

        def sign_in():
            first = attempt in ("initial", "sd-initial", "sd-ram", "mismatch")
            if NEW_LOGIN:
                login(expect, send, first=first, password=key)
                check(b"test ! -f /etc/omegapi-first-login")
                return
            # Historical cards have a different ttyS0 setup.
            if attempt not in ("sd-ram", "mismatch"):
                if first:
                    expect(b"New password: ")
                    send(key)
                    expect(b"Retype new password: ")
                    send(key)
                expect(b"omegapi login: ")
                send(b"root")
                expect(b"Password: ")
                send(key)
            expect(b"root@omegapi:~# ")

        try:
            expect(b"OMEGAPI-INIT Waiting for ")
            if attempt == "sd-ram":
                expect(b"OMEGAPI-IMAGE CRC and length OK")
                expect(b"OMEGAPI-ROOT RAM session.")
                expect(b"Debian release 12.")
                expect(b"PID 1 executable /usr/sbin/init")
                expect(b"Root filesystem overlay")
                expect(b"Carrier /dev/sda1 ext4 ro,noload")
                sign_in()
                check(b"grep -q ' / overlay ' /proc/mounts")
            elif attempt == "mismatch":
                expect(b"OMEGAPI-DISK No matching ext4 UUID")
                expect(b"OMEGAPI-ROOT RAM session.")
                expect(b"Root filesystem overlay")
                sign_in()
                check(
                    b"! omega wifi ap OmegaPI-Sim --save --password-stdin </dev/null && test ! -e /etc/omegapi/ap.json"
                )
            else:
                dev = b"/dev/sda2" if whole_card else b"/dev/sdb"
                expect(b"OMEGAPI-DISK Writable Debian root on " + dev)
                expect(b"Debian release 12.")
                expect(b"PID 1 executable /usr/sbin/init")
                if whole_card:
                    expect(b"Carrier /dev/sda1 ext4 ro,noload")
                expect(b"Debian ext4 persistent root")
                if b"RAM session." in buf or b"RAM trial." in buf:
                    raise RuntimeError("Persistent boot reported a temporary root")
                sign_in()
                if usb:
                    check(
                        b"for i in $(seq 1 30); do test -f /mnt/sdc1/note.txt && break; sleep 1; done; "
                        b"grep -qx 'OmegaPI USB data' /mnt/sdc1/note.txt && "
                        b"omega-usb list | grep -F 'sdc1 /mnt/sdc1 (ro)'"
                    )
                    check(b"! touch /mnt/sdc1/no-write && ! omega-usb mount sda1 --write")
                    check(b"omega-usb unmount sdc1 && test ! -e /mnt/sdc1")
                    if attempt == "repeat":
                        check(
                            b"omega-usb mount sdc1 --write && echo usb-ok >/mnt/sdc1/check && "
                            b"omega-usb unmount sdc1 && omega-usb scan && "
                            b"grep -qx usb-ok /mnt/sdc1/check && omega-usb unmount sdc1"
                        )
                if attempt == "sd-initial":
                    check(b"echo persisted >/root/card-check && sync")
                elif attempt == "sd-repeat":
                    check(b"grep -qx persisted /root/card-check && test ! -e /etc/omegapi-first-login")
                    check(b"block info /dev/sda2 | grep -F '/dev/sda2:'")
                elif attempt == "initial":
                    check(b"echo persisted >/root/lab-check")
                    check(
                        b"uci set system.ntp.enabled=0 && uci commit system && "
                        b"uci get system.ntp.enabled | grep -qx 0"
                    )
                    check(
                        b"for n in $(seq 1 60); do test -s /run/omega-wifi-start && break; sleep 1; done; "
                        b"grep -qx ready /run/omega-wifi-start"
                    )
                    check(b"iw dev ap0 info | grep -q 'ssid Omega-' && test -s /run/omegapi/sshd.pid")
                    check(
                        b"uci set onion.console.setup=1 && uci set onion.console.install=1 && "
                        b"uci commit onion && console-install-tool && uci get onion.console.install | grep -qx 0"
                    )
                    check(b"sha256sum /etc/ssh/ssh_host_ed25519_key.pub >/root/host-check && omega wifi ap-stop")
                    # Random, guest-only passphrase. Only a derived key may persist.
                    check(
                        b"umask 077 && head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \\n' >/run/radio.key"
                    )
                    check(
                        b"omega wifi ap OmegaPI-Sim --channel 9 --password-stdin --save </run/radio.key"
                    )
                    check(
                        b"test $(stat -c %a /etc/omegapi/ap.json) = 600 && ! grep -Fqf /run/radio.key /etc/omegapi/ap.json"
                    )
                    check(
                        b"ip link add lan0 type veth peer name wire && "
                        b"onion -t ethernet host && test ! -f /etc/omegapi/ethernet-mode && "
                        b"onion -t ethernet off && onion ethernet host && "
                        b"grep -qx host /etc/omegapi/ethernet-mode && onion -t ethernet off"
                    )
                    check(b"omega wifi ap-stop && uci set onion.console.install=2 && uci commit onion && sync")
                else:
                    check(
                        b"grep -qx persisted /root/lab-check && test ! -e /etc/omegapi-first-login"
                    )
                    check(
                        b"for n in $(seq 1 60); do test -s /run/omega-wifi-start && break; sleep 1; done; grep -qx ready /run/omega-wifi-start"
                    )
                    check(b"sha256sum -c /root/host-check && test -s /run/omegapi/sshd.pid")
                    check(b"uci get onion.console.install | grep -qx 0 && omega-web status")
                    check(
                        b"! pidof chronyd && uci set system.ntp.enabled=1 && "
                        b"uci commit system && uci get system.ntp.enabled | grep -qx 1 && "
                        b"onion -j time refresh | grep -F '\"running\": true'"
                    )
                    check(
                        b"iw dev ap0 info | grep -q 'channel 9 ' && omega wifi profiles | grep -qx 'ap saved'"
                    )
                    check(
                        b"omega wifi forget all && test ! -e /etc/omegapi/ap.json && omega wifi disconnect"
                    )
                    check(
                        b"ip link add lan0 type veth peer name wire && omega wifi boot && "
                        b"ip -4 addr show dev lan0 | grep -F 192.168.100.1/24 && "
                        b"onion ethernet off && test ! -e /etc/omegapi/ethernet-mode && "
                        b"test ! -e /sys/class/net/ap0 && "
                        b"test ! -e /run/omegapi/hostapd.conf && test ! -e /run/omegapi/sshd.pid"
                    )
                    print("Saved WPA2 AP restored on boot and removed on request")
            send(b"/sbin/reboot")
            if guest.wait(timeout=90):
                raise RuntimeError("Guest reboot failed")
            print(attempt, "passed", flush=True)
        finally:
            if guest.poll() is None:
                guest.terminate()
                guest.wait(timeout=15)
            # Retain boot diagnostics only.
            evidence = bytes(buf).split(b"OMEGAPI-CHECK-END")[0]
            (BUILD / f"disk-{attempt}.log").write_bytes(
                evidence.replace(key, b"[redacted]")
            )


def check_cards():
    # Never boot a release file writable. Passwords and test data live only
    # on a temporary copy that the two persistent boots share.
    with tempfile.TemporaryDirectory() as tmp:
        key = secrets.token_hex(18).encode()
        for kind, attempts in (("ram", ["sd-ram"]),
                               ("persistent", ["sd-initial", "sd-repeat"])):
            base = BUILD / "cards" / f"OmegaPI-{kind}.img"
            copy = Path(tmp) / base.name
            shutil.copyfile(base, copy)
            for attempt in attempts:
                boot(copy, None, attempt, key, whole_card=True)
    print("Whole-card tests passed, including first login and a second boot")


def main():
    # Only a temporary copy of the proposed image is writable in QEMU.
    with tempfile.TemporaryDirectory() as t:
        temp = Path(t)
        data = temp / "root.ext4"
        shutil.copyfile(DIR / "debian.ext4", data)
        key = secrets.token_hex(18).encode()
        before = digest(data)
        boot(carrier(temp, f"USB {uuid.uuid4()}\n"), data, "mismatch", key)
        if digest(data) != before:
            raise RuntimeError("Unselected data disk changed")
        card = carrier(temp, (DIR / (NAME + ".root")).read_text())
        usb = usb_drive(temp)
        initial_digest = digest(usb)
        boot(card, data, "initial", key, usb=usb)
        if digest(usb) != initial_digest:
            raise RuntimeError("Read-only attach modified USB data")
        boot(card, data, "repeat", key, usb=usb)
        print("USB read-only mount, explicit write and saved Ethernet mode verified")
        subprocess.run(["e2fsck", "-fn", data], check=True)
        print("Persistent root, password setup and two boots verified")


if __name__ == "__main__":
    if sys.argv[1:] == ["--cards"]:
        check_cards()
    elif len(sys.argv) == 1:
        main()
    else:
        sys.exit("Usage: qemu-disk.py [--cards]")
