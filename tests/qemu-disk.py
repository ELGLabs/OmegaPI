#!/usr/bin/env python3
"""Check optional persistent-root selection with disposable virtual disks only."""

import hashlib
import os
from pathlib import Path
import secrets
import select
import shutil
import subprocess
import tempfile
import time
import uuid

BUILD = Path("build")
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


def boot(card, writable, attempt, key):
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
        "build/test-initrd.gz",
        "-append",
        "console=ttyS0,115200n8 panic=5 rdinit=/init",
        "-drive",
        f"file={card},format=raw,if=ide,index=0,snapshot=on",
        "-drive",
        f"file={writable},format=raw,if=ide,index=1",
    ]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as guest:
        buf = bytearray()
        start = 0
        end = time.monotonic() + 300

        def expect(marker):
            nonlocal start
            print(attempt, "Waiting for", marker, flush=True)
            while marker not in buf[start:]:
                if (
                    time.monotonic() > end
                    or b"Kernel panic" in buf
                    or b"OMEGAPI-ERROR" in buf
                ):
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

        try:
            if attempt == "mismatch":
                expect(b"OMEGAPI-DISK No matching ext4 UUID")
                expect(b"Root filesystem overlay")
                expect(b"root@omegapi:~# ")
            else:
                expect(b"OMEGAPI-DISK Writable Debian root on /dev/sdb")
                expect(b"PID 1 executable /usr/sbin/init")
                expect(b"Debian ext4 persistent root")
                if attempt == "initial":
                    expect(b"New password: ")
                    send(key)
                    expect(b"Retype new password: ")
                    send(key)
                expect(b"omegapi login: ")
                send(b"root")
                expect(b"Password: ")
                send(key)
                expect(b"root@omegapi:~# ")
                if attempt == "initial":
                    send(b"echo persisted >/root/lab-check && sync && echo DISK-'OK'")
                else:
                    send(
                        b"grep -qx persisted /root/lab-check && test ! -e /etc/omegapi-first-login && echo DISK-'OK'"
                    )
                expect(b"DISK-OK\r")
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
        for attempt in ("initial", "repeat"):
            boot(card, data, attempt, key)
        subprocess.run(["e2fsck", "-fn", data], check=True)
        print("Persistent root, password setup and two boots verified")


if __name__ == "__main__":
    main()
