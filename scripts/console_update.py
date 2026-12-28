#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check and send an official console bundle to a previously paired OmegaPI AP."""

import argparse
import hashlib
import io
import lzma
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath

ARCHIVE = "OmegaPI-console.tar.xz"
BUNDLE = "OmegaPI-console"
PUBLIC = {
    "6c56a288060322f9f969732c52ef1acccd3e407cef03d04a64c5de196556864a": "v0.6.0",
    "6d6e386b2be8c5a4c8dc8055087e54d1b58469bc350b45baeb55bccc83b17e59": "v0.7.0",
}
MIB = 1 << 20
LINKS = {"omega", "onion", "wifisetup", "omega-compat", "omega-expansion"}
AP = "192.168.3.1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_file(path, limit):
    require(
        not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit,
        f"Check the file {path.name} in {path.parent}",
    )
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, f"Unexpected size for {path.name}")
    return data


def inspect_bundle(data):
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=64 * MIB)
    payload = decoder.decompress(data, max_length=32 * MIB)
    require(decoder.eof and not decoder.unused_data, "Incomplete or oversized XZ file")
    names, regular, dirs = set(), set(), set()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tar:
        for item in tar:
            name = item.name
            path = PurePosixPath(name)
            require(
                len(names) < 800
                and name not in names
                and re.fullmatch(r"[a-zA-Z0-9_./+%~-]{1,220}", name)
                and name == str(path)
                and path.parts[0] == BUNDLE
                and ".." not in path.parts
                and (name == BUNDLE or str(path.parent) in dirs)
                and not item.mode & 0o7000,
                "Unexpected file in the console archive",
            )
            names.add(name)
            if item.isdir():
                dirs.add(name)
            elif item.issym():
                require(
                    str(path.parent) == BUNDLE + "/files/usr/local/sbin"
                    and item.linkname in LINKS,
                    "Unexpected command link",
                )
            elif item.isreg() and not item.issparse():
                regular.add(name)
            else:
                raise ValueError("Unexpected archive entry type")
    require(
        {BUNDLE + "/install.py", BUNDLE + "/SHA256SUMS"} <= regular
        and {BUNDLE + "/files", BUNDLE + "/packages"} <= dirs,
        "Incomplete application archive",
    )
    return BUNDLE + "/console-0.6.0.sha256" in regular


def verified(directory):
    lines = read_file(directory / "SHA256SUMS", 65536).decode("ascii").splitlines()
    rows = [line for line in lines if line.endswith("  " + ARCHIVE)]
    require(len(rows) == 1, "Expected one matching entry in SHA256SUMS")
    data = read_file(directory / ARCHIVE, 12 * MIB)
    digest = hashlib.sha256(data).hexdigest()
    require(rows[0] == digest + "  " + ARCHIVE, "Console archive checksum mismatch")
    can_restore = inspect_bundle(data)
    return data, digest, can_restore


def address(value):
    match = re.fullmatch(r"192\.168\.(0|[1-9][0-9]{0,2})\.1", value)
    if not match or int(match[1]) > 255:
        raise argparse.ArgumentTypeError("Enter the Omega AP address, e.g. 192.168.3.1")
    return value


def remote_script(digest, preview, rollback):
    require(re.fullmatch(r"[a-f0-9]{64}", digest), "Invalid checksum")
    install = "python3 -IB OmegaPI-console/install.py"
    if rollback:
        install += " --rollback"
    return "\n".join(
        [
            "set -eu",
            "umask 077",
            "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            'test "$(id -u)" = 0',
            "grep -qx 'Debian ext4 persistent root' /run/omega-origin",
            (
                "test \"$(df -Pk /root | awk 'END {print $4}')\" -ge 49152 || "
                "{ echo 'Free 48 MiB on the card first.' >&2; exit 1; }"
            ),
            "work=$(mktemp -d /root/omegapi-console.XXXXXXXX)",
            "trap 'cd / && rm -rf -- \"$work\"' EXIT",
            'cd "$work"',
            "cat >bundle.tar.xz",
            "echo '" + digest + "  bundle.tar.xz' | sha256sum -c --quiet -",
            "tar -xJf bundle.tar.xz",
            install + " --check",
            ":" if preview else install,
        ]
    )


def send(host, data, digest, preview, rollback):
    # OpenSSH verifies the host and asks for the password on the user's tty.
    # The archive is the only content sent through standard input.
    result = subprocess.run(
        [
            "ssh",
            "-T",
            "-a",
            "-x",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "ConnectTimeout=12",
            "-o",
            "ServerAliveInterval=15",
            "root@" + address(host),
            remote_script(digest, preview, rollback),
        ],
        input=data,
        check=False,
        stdout=subprocess.PIPE,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    for line in output.splitlines():
        print("".join(c for c in line[:500] if c.isprintable()), flush=True)
    marker = (
        "OMEGAPI-CONSOLE-CHECK-OK"
        if preview
        else "OMEGAPI-CONSOLE-RESTORED"
        if rollback
        else "OMEGAPI-CONSOLE-INSTALLED"
    )
    if result.returncode or marker not in output.splitlines():
        raise RuntimeError(
            "Completion was not confirmed. Check the board from UART before retrying."
        )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--folder", type=Path, default=Path.home() / "Downloads")
    p.add_argument("--address", type=address, default=AP)
    p.add_argument("--vi", action="store_true", help="Tiếng Việt")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Inspect local files only")
    mode.add_argument(
        "--preview", action="store_true", help="Check compatibility over SSH"
    )
    mode.add_argument(
        "--install", action="store_true", help="Preview and apply the update"
    )
    mode.add_argument(
        "--rollback", action="store_true", help="Restore the last application"
    )
    args = p.parse_args(argv)
    vi = args.vi or os.environ.get("LANG", "").lower().startswith("vi")

    def tr(en, vn):
        return vn if vi else en

    folder = args.folder.expanduser()
    data, digest, can_restore = verified(folder)
    print("SHA-256 OK", digest)
    print(
        "OmegaPI " + PUBLIC[digest]
        if digest in PUBLIC
        else tr(
            "Check this build against its trusted source.",
            "Đối chiếu mã trên với bản tải từ nguồn tin cậy.",
        )
    )
    if args.check:
        return
    print(
        tr(
            "Use only a trusted OmegaPI archive. Join the board's Wi-Fi. Verify its SSH host key first.",
            "Chỉ dùng gói OmegaPI tin cậy. Kết nối Wi-Fi của bo và xác minh khóa máy chủ SSH trước.",
        )
    )
    print("OmegaPI", args.address)
    if not (args.preview or args.install or args.rollback):
        print(
            tr(
                "1. Preview only\n2. Update web and CLI\n3. Undo the last update",
                "1. Chỉ kiểm tra\n2. Cập nhật web và dòng lệnh\n3. Quay lại bản trước",
            )
        )
        choice = input(
            tr("Choose 1–3 or Enter to cancel. ", "Chọn 1–3 hoặc Enter để hủy. ")
        ).strip()
        if choice not in ("1", "2", "3"):
            print(tr("Cancelled.", "Đã hủy."))
            return
        args.preview, args.rollback = choice == "1", choice == "3"
    if args.rollback:
        require(
            can_restore, "Use the update bundle that installed the current console"
        )
    if not args.preview:
        print(
            tr(
                "Save your work. This closes web sessions and the web Terminal. Keep the board powered.",
                "Lưu công việc trước. Phiên web và Terminal trên web sẽ đóng. Giữ nguyên nguồn bo.",
            )
        )
        action = "RESTORE" if args.rollback else "UPDATE"
        reply = input(
            tr(
                f"Type {action} to continue or Enter to cancel. ",
                f"Gõ {action} để tiếp tục hoặc Enter để hủy. ",
            )
        )
        if reply.strip() != action:
            print(tr("Cancelled.", "Đã hủy."))
            return
    send(args.address, data, digest, args.preview, args.rollback)
    if args.preview:
        print(
            tr(
                "Check complete. The application was left in place.",
                "Đã kiểm tra. Ứng dụng vẫn giữ nguyên.",
            )
        )
    else:
        print(
            tr("Sign in again at", "Đăng nhập lại tại"),
            f"https://{args.address}/OnionOS/",
        )


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Stopped. Check the board before trying another update.")
    except (OSError, ValueError, RuntimeError, lzma.LZMAError, tarfile.TarError) as exc:
        sys.exit(f"OmegaPI: {exc}")
