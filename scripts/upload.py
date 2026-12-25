"""Local, resumable transfer of the Debian squashfs. Requires a quiescent board console."""

import base64
import hashlib
import re
import sys
import time
import traceback
from pathlib import Path

from delta import BLOCK, Delta, record
from payload import name_for
from serial_io import ROOT, Link


def checked(link, command, token=b"OMEGA-OK", timeout=8):
    reply = link.shell(command + " && echo OMEGA-OK", timeout)
    if b"\n" + token + b"\r" not in reply:
        raise RuntimeError("board command failed: " + repr(reply[-210:]))
    return reply


def validate_overlay(hw):
    mem = re.search(rb"MemTotal:\s+(\d+) kB", hw)
    space = re.search(rb"/dev/mmcblk0p1\s+\d+\s+\d+\s+(\d+)\s+\d+%\s+/overlay", hw)
    if b"Onion Omega2+" not in hw or b"/dev/mmcblk0p1 /overlay ext4 rw" not in hw:
        raise RuntimeError("Expected the Omega2+ profile with SD extroot on mmcblk0p1")
    if not mem or int(mem[1]) < 110000 or not space or int(space[1]) < 65536:
        raise RuntimeError(
            "Need the 128 MiB model and at least 64 MiB free on the SD overlay"
        )


def prepare(link):
    hw = link.shell(
        "cat /tmp/sysinfo/model; grep ' /overlay ext4 ' /proc/mounts; head -1 /proc/meminfo; df -k /overlay | tail -1"
    )
    validate_overlay(hw)
    code = (ROOT / "out/sd-upload-rx").read_bytes()
    digest = hashlib.sha256(code).hexdigest()
    if (
        f"{digest}  sd-upload-rx"
        not in (ROOT / "out/SHA256SUMS").read_text().splitlines()
    ):
        raise ValueError("SD upload receiver hash mismatch")
    location = "/tmp/omega-xfer-" + digest[:12]
    if b"\nMATCH\r" not in link.shell(
        f"test -f {location}/rx && echo '{digest}  {location}/rx' | sha256sum -c - && chmod 700 {location}/rx && echo MATCH"
    ):
        checked(link, "mkdir -m 700 " + location)
        data = base64.b64encode(code).decode("ascii")
        for i in range(0, len(data), 348):
            checked(link, "echo '" + data[i : i + 348] + "' >>" + location + "/bin.b64")
        checked(
            link,
            f"base64 -d {location}/bin.b64 >{location}/rx && echo '{digest}  {location}/rx' | sha256sum -c - && chmod 700 {location}/rx",
        )
    return location + "/rx"


def validate_receiver(header, pos, speed):
    # The MIPS receiver reports the resume offset and negotiated baud rate.
    expected = f"OMEGA-RX {pos} {speed}".encode("ascii")
    if not header.splitlines() or header.splitlines()[-1] != expected:
        raise RuntimeError("Mismatched receiver offset or baud rate")


def transfer(link, rx, data, folder, speed, log, delta=None):
    length = len(data)
    digest = hashlib.sha256(data).hexdigest()
    checked(
        link, f"(umask 077; [ -d {folder} ] || mkdir {folder}) && test ! -L {folder}"
    )
    checked(
        link,
        f"test ! -L {folder}/payload.part && (test ! -e {folder}/payload.part || test -f {folder}/payload.part)",
    )
    base_arg = ""
    if delta is not None:
        source = f"{folder}/{delta.name}"
        old_hash = hashlib.sha256(delta.base).hexdigest()
        checked(
            link,
            f"test -f {source} && test ! -L {source} && echo '{old_hash}  {source}' | sha256sum -c -",
            timeout=120,
        )
        base_arg = " " + delta.name
        log("Verified read-only base " + delta.name)
    reply = link.shell(
        f"(cd {folder} && if [ -f payload.part ]; then wc -c <payload.part; else echo 0; fi)"
    )
    m = re.search(rb"\n\s*(\d+)\r", reply)
    if not m:
        raise RuntimeError("Cannot stat payload")
    pos = int(m[1])
    if pos > length or (pos != length and pos % BLOCK):
        raise RuntimeError("Bad offset " + str(pos))
    if pos:
        prefix = hashlib.sha256(data[:pos]).hexdigest()
        checked(
            link, f"echo '{prefix}  {folder}/payload.part' | sha256sum -c -", timeout=90
        )
    log(f"Writing {length} bytes starting at {pos}, sha256={digest}, baud={speed}")
    if pos < length:
        cmd = f"(cd {folder} && {rx} {length} {speed} {pos}{base_arg})"
        link.send(cmd.encode("ascii") + b"\r")
        header = link.read_to(
            rb"OMEGA-RX [0-9]+ [0-9]+\r?\n|root@Omega-[0-9A-Fa-f]{4}:/# ", 6
        )
        validate_receiver(header, pos, speed)
        time.sleep(0.08)
        link.raw(speed)
        start = pos
        t0 = last = time.monotonic()
        bad = errors = 0
        while pos < length:
            block = data[pos : pos + BLOCK]
            frame = record(pos, block, delta if not bad else None)
            link.send(frame)
            try:
                ack = link.read_to(rb"(?:OK|RETRY) \d+\n", 3)
                nextpos = int(ack.rstrip().split()[-1])
            except (TimeoutError, ValueError):
                nextpos = pos
                log("Timeout waiting for ACK at " + str(pos))
                link.buf = b""
                link.send(b"\n")
                ack = link.read_to(rb"RETRY \d+\n", 2)
                nextpos = int(ack.rstrip().split()[-1])
            if nextpos == pos + len(block):
                pos = nextpos
                bad = 0
            elif nextpos == pos:
                bad += 1
                errors += 1
                if bad > 4:
                    link.send(b"STOP\n")
                    raise RuntimeError("Retry limit")
            else:
                link.send(b"STOP\n")
                raise RuntimeError("Receiver offset mismatch")
            if time.monotonic() - last >= 25 or pos == length:
                last = time.monotonic()
                rate = (pos - start) / (last - t0)
                if not rate:
                    continue
                log(
                    f"{pos}/{length} bytes ({pos / length:.1%}), {rate:.0f} bytes/s, ETA {(length - pos) / rate:.0f}s, retries {errors}"
                )
        link.raw()
        try:
            link.read_to(rb"root@Omega-[0-9A-Fa-f]{4}:/# ", 3)
        except TimeoutError:
            link.shell("")
    checked(
        link, f"echo '{digest}  {folder}/payload.part' | sha256sum -c -", timeout=90
    )
    log("SHA256 verified by board")
    if delta is not None:
        log(f"Referenced {delta.copied} bytes from the previous root")


def main():
    mode = sys.argv[1]
    speed = int(sys.argv[2])
    if mode not in ("test", "send", "kernel", "paired", "delta") or speed not in (
        115200,
        500000,
    ):
        raise ValueError()
    with open(ROOT / "build" / ("transfer-" + mode + ".log"), "a", buffering=1) as f:

        def log(msg):
            print(time.strftime("%F %T"), msg, file=f, flush=True)

        try:
            delta = None
            if mode == "delta":
                previous = Path(sys.argv[3])
                if (
                    previous.is_symlink()
                    or not previous.is_file()
                    or previous.stat().st_size > 64 * 1024**2
                ):
                    raise ValueError("Expected an old root image")
                delta = Delta(previous.read_bytes())
            with Link(log) as link:
                link.shell("")
                rx = prepare(link)
                log("Temporary MIPS receiver verified")
                data = (ROOT / "out/debian12-mipsel.sqfs").read_bytes()
                if mode == "test":
                    data = data[:122946]
                    folder = "/tmp/omega-test-" + str(int(time.time()))
                else:
                    folder = "/overlay/omegapi-bookworm"
                    name = name_for(data)
                    if mode in ("kernel", "paired"):
                        from kermit_omega import verify_image

                        digest = hashlib.sha256(data).hexdigest()
                        checked(
                            link,
                            f"echo '{digest}  {folder}/{name}' | sha256sum -c -",
                            timeout=120,
                        )
                        data = verify_image(ROOT / "out/omega2s-7.4-ram.uImage")
                        name = (
                            "omega.uimg"
                            if mode == "kernel"
                            else f"omega-{digest[:16]}.uimg"
                        )
                    log("SD destination " + folder + "/" + name)
                    if b"\nEXISTS\r" in link.shell(
                        f"test -e {folder}/{name} && echo EXISTS"
                    ):
                        raise RuntimeError("Will not replace an existing root image")
                transfer(link, rx, data, folder, speed, log, delta)
                if mode == "test":
                    checked(link, f"rm {folder}/payload.part && rmdir {folder}")
                else:
                    checked(
                        link,
                        f"(cd {folder} && test ! -e {name} && test ! -L {name} && mv payload.part {name} && sync)",
                        timeout=25,
                    )
                log("COMPLETE")
                link.send(b"\r")
        except (OSError, ValueError, RuntimeError, EOFError, KeyboardInterrupt):
            traceback.print_exc(file=f)
            log("STOPPED")
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
