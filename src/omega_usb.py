#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Mount USB data partitions only, under /mnt like Onion firmware 0.3.4."""

import argparse
import fcntl
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

BLOCK = Path("/sys/class/block")
MOUNTS = Path("/proc/self/mountinfo")
SWAPS = Path("/proc/swaps")
DEV = Path("/dev")
TARGETS = Path("/mnt")
DISABLED = Path("/etc/omegapi/no-usb-automount")
STATE = Path("/run/omega-usb")
NAME = re.compile(r"(sd[a-z]{1,2})([1-9][0-9]{0,2})")
TYPES = {"ext4": "ext4", "vfat": "vfat", "exfat": "exfat"}


def mounts():
    for line in MOUNTS.read_text().splitlines():
        fields = line.split()
        yield fields[2], fields[4], fields[5].split(",")


def partition(name):
    match = NAME.fullmatch(name)
    if not match:
        raise ValueError("Use a USB partition name such as sda1")
    path = (BLOCK / name).resolve(strict=True)
    disk = path.parent
    if (
        disk.name != match[1]
        or (path / "partition").read_text().strip() != match[2]
        or not any(re.fullmatch("usb[0-9]+", part) for part in disk.parts)
    ):
        raise ValueError("Expected a partition on USB mass storage")
    dev = DEV / name
    node = dev.lstat()
    number = (path / "dev").read_text().strip()
    if (
        not stat.S_ISBLK(node.st_mode)
        or number != f"{os.major(node.st_rdev)}:{os.minor(node.st_rdev)}"
    ):
        raise ValueError("Device node does not match the USB partition")
    # Refuse all partitions of the running root disk, including a USB root.
    siblings = [disk] + [
        p for p in disk.glob(disk.name + "*") if (p / "partition").is_file()
    ]
    ids = {(p / "dev").read_text().strip() for p in siblings}
    if any(mid in ids and where == "/" for mid, where, _ in mounts()):
        raise ValueError("The running root uses this disk")
    if any(
        (p / "holders").is_dir() and any((p / "holders").iterdir()) for p in siblings
    ):
        raise ValueError("A storage stack already uses this disk")
    if SWAPS.exists() and any(
        row.split()[0] == str(dev)
        for row in SWAPS.read_text().splitlines()[1:]
        if row.strip()
    ):
        raise ValueError("The partition is in use as swap")
    return dev, number


def options(kind, writable):
    if kind not in TYPES:
        raise ValueError("Use a FAT, exFAT or ext4 data volume")
    flags = ["rw" if writable else "ro", "nodev", "nosuid", "noexec"]
    if kind == "ext4" and not writable:
        flags.append("noload")
    if kind in ("vfat", "exfat"):
        flags.append("umask=077")
    if kind == "vfat":
        flags.append("utf8")
    return ",".join(flags)


def operate(name, action, writable=False):
    dev, number = partition(name)
    target = TARGETS / name
    entries = list(mounts())
    current = [
        (mid, where, flags)
        for mid, where, flags in entries
        if mid == number or where == str(target)
    ]
    if action == "list":
        print(
            name,
            *(
                f"{where} ({flags[0]})"
                for mid, where, flags in current
                if mid == number
            ),
        )
        return
    if target.is_symlink() or TARGETS.resolve(strict=True) != TARGETS:
        raise ValueError("Expected a real mount directory")
    marker = STATE / name
    if action == "unmount":
        if (
            len(current) != 1
            or current[0][:2] != (number, str(target))
            or not marker.exists()
            or marker.read_text() != number
        ):
            raise ValueError("Only an OmegaPI-managed USB mount can be released")
        subprocess.run(["umount", "--", str(target)], check=True)
        marker.unlink()
        target.rmdir()
        print("Unmounted", target)
        return
    if current:
        if action == "scan":
            return
        raise ValueError("Already in use. Unmount first to change write access.")
    kind = subprocess.check_output(
        ["blkid", "-p", "-o", "value", "-s", "TYPE", str(dev)], text=True, timeout=8
    ).strip()
    flags = options(kind, writable)
    target.mkdir(mode=0o700, exist_ok=True)
    if not target.is_dir() or any(target.iterdir()):
        raise ValueError("Expected an empty mount directory")
    subprocess.run(
        ["mount", "-i", "-t", TYPES[kind], "-o", flags, str(dev), str(target)],
        check=True,
    )
    marker.write_text(number)
    print(name, "mounted", target, flags)


def main(argv):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = p.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    commands.add_parser("scan").add_argument("device", nargs="?")
    for op in ("mount", "unmount"):
        cmd = commands.add_parser(op)
        cmd.add_argument("device")
        if op == "mount":
            cmd.add_argument(
                "--write",
                action="store_true",
                help="Mount this data partition read-write",
            )
    args = p.parse_args(argv)
    if os.geteuid():
        raise PermissionError("Run omega-usb as root")
    if args.action == "scan" and DISABLED.exists():
        return
    STATE.mkdir(mode=0o700, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action in ("mount", "unmount"):
            operate(args.device, args.action, getattr(args, "write", False))
            return
        names = (
            [args.device]
            if getattr(args, "device", None)
            else sorted(p.name for p in BLOCK.glob("sd*") if NAME.fullmatch(p.name))
        )
        for name in names:
            try:
                operate(name, args.action)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                if args.action == "scan" and getattr(args, "device", None):
                    print(name, error, file=sys.stderr)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"omega-usb: {error}")
