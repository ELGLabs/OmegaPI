#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Start the public Debian card once via an idle macOS USB UART."""

import argparse
import contextlib
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

# A double-clickable entry point and an isolated python -I invocation share
# exactly the same checkout. Never import modules from a downloaded kit.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kermit_omega
import uboot_bundle

TAG = "v0.6.0"
URL = "https://github.com/ELGLabs/OmegaPI/releases/download/" + TAG + "/"
BOOT = "OmegaPI-boot-kit.zip"
UBOOT = "OmegaPI-uboot.zip"
KERNEL = "omega2s-7.4-ram.uImage"
ROOTFS = "debian12-mipsel.sqfs"
ARCHIVES = {
    BOOT: (
        181614798,
        "f05813b8bf1a3dc2a1c2df9735c9a93a9a30876bc5fb27817c643e2410193a7c",
    ),
    UBOOT: (
        1796061,
        "9a1860f936c251e5c48b6d4f68689c7bb0bf0b1a6f55009152ebb9d09cc848d0",
    ),
}
KIT = {
    "SHA256SUMS": 8192,
    KERNEL: 16 << 20,
    ROOTFS: 64 << 20,
    "omega2s-128.dtb": 256 << 10,
    "uart-to-ram.bin": 4096,
    "REVISION": 41,
    "rootfs.sha256": 256,
}
PAIR_ID = "13c9aa8ba83d14fd"


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition, text):
    if not condition:
        raise ValueError(text)


def check_archive(path, name):
    size, digest = ARCHIVES[name]
    require(
        not path.is_symlink()
        and path.is_file()
        and path.stat().st_size == size
        and sha256_file(path) == digest,
        f"Expected the original {TAG} file {name}",
    )


def fetch(directory, name):
    # Deliberately prefer an already downloaded archive. Never replace an
    # unfamiliar file in Downloads, even if it has the expected name.
    path = directory / name
    if path.exists() or path.is_symlink():
        check_archive(path, name)
        return path
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=".omegapi-", delete=False
    ) as temp:
        partial = Path(temp.name)
    try:
        print(f"{TAG} · {name}", flush=True)
        subprocess.run(
            [
                "/usr/bin/curl",
                "--fail",
                "--show-error",
                "--progress-bar",
                "--location",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--max-time",
                "900",
                "--retry",
                "2",
                "--max-filesize",
                str(ARCHIVES[name][0]),
                "--output",
                str(partial),
                URL + name,
            ],
            check=True,
        )
        check_archive(partial, name)
        os.link(partial, path)
        return path
    finally:
        partial.unlink(missing_ok=True)


def members(archive, wanted):
    names = archive.namelist()
    for name, limit in wanted.items():
        require(names.count(name) == 1, f"Missing or duplicate file {name}")
        info = archive.getinfo(name)
        require(
            0 < info.file_size <= limit and not info.is_dir(),
            f"Unexpected size for {name}",
        )
        yield name, archive.read(info)


def prepare(folder, work, *, download=False):
    """Validate the published pair before opening any device."""
    paths = {}
    for name in ARCHIVES:
        if download:
            paths[name] = fetch(folder, name)
        else:
            paths[name] = folder / name
            check_archive(paths[name], name)
    images = work / "out"
    probe = work / "build"
    images.mkdir()
    probe.mkdir()
    with zipfile.ZipFile(paths[BOOT]) as kit:
        for name, data in members(kit, KIT):
            (images / name).write_bytes(data)
    with zipfile.ZipFile(paths[UBOOT]) as boot:
        loader = dict(
            members(
                boot, {"sd-read.bin": 16384, "monitor-pair.h": 256, "SD-REVISION": 41}
            )
        )
    require(
        uboot_bundle.sha(loader["sd-read.bin"]) == uboot_bundle.PROBE_SHA,
        "Unrecognized SD reader",
    )
    (probe / "sd-read.bin").write_bytes(loader["sd-read.bin"])
    require(
        (images / "REVISION").read_bytes() == loader["SD-REVISION"],
        "Mixed release revisions",
    )
    checks = (images / "SHA256SUMS").read_text().splitlines()
    for name in KIT.keys() - {"SHA256SUMS"}:
        require(
            f"{sha256_file(images / name)}  {name}" in checks,
            f"Digest mismatch for {name}",
        )
    kernel = kermit_omega.verify_image(images / KERNEL)
    root = (images / ROOTFS).read_bytes()
    pair = uboot_bundle.pair(root, kernel)
    require(
        pair == loader["monitor-pair.h"] and uboot_bundle.sha(root)[:16] == PAIR_ID,
        "The SD reader and Debian kit do not match",
    )
    return kernel


def devices():
    from serial_io import PORT

    return sorted(
        p
        for p in Path("/dev").glob("cu.*")
        if PORT.fullmatch(str(p)) and not p.is_symlink() and p.is_char_device()
    )


def choose_port(ports, selected):
    if selected:
        require(selected in ports, "Choose a listed USB serial port.")
        return selected
    if not ports:
        raise ValueError(
            "No USB serial adapter found. Check the USB cable and adapter."
        )
    if len(ports) == 1:
        return ports[0]
    for index, path in enumerate(ports, 1):
        print(f"{index}. {path}")
    choice = input("USB serial port number / Số cổng USB serial: ").strip()
    require(choice.isdecimal() and 1 <= int(choice) <= len(ports), "No port selected.")
    return ports[int(choice) - 1]


@contextlib.contextmanager
def exclusive_uart(port):
    import fcntl
    import termios

    from serial_io import PORT

    require(
        PORT.fullmatch(str(port)) and not port.is_symlink() and port.is_char_device(),
        "Choose a macOS USB serial adapter",
    )
    other = port.with_name(port.name.replace("cu.", "tty.", 1))
    aliases = [str(p) for p in (port, other) if p.exists()]

    def owners():
        result = subprocess.run(
            ["/usr/sbin/lsof", "-nP", "-t", *aliases],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        require(
            result.returncode in (0, 1) and not result.stderr.strip(),
            "Cannot check serial port use. Close other serial applications.",
        )
        return set(result.stdout.split())

    require(
        not owners(), "Serial port in use. Close Screen or other serial programs first."
    )
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        require(
            stat.S_ISCHR(os.fstat(fd).st_mode) and os.ttyname(fd) == str(port),
            "Expected a USB serial device",
        )
        fcntl.ioctl(fd, termios.TIOCEXCL)
        require(owners() == {str(os.getpid())}, "USB serial port is shared. Stop here.")
        yield fd
    finally:
        os.close(fd)


def start(port, work, kernel, vi):
    import ram_boot
    from serial_io import Link

    def tr(en, vn):
        return vn if vi else en

    print(
        tr(
            "Leave the board OFF with the matching card inserted.",
            "Tắt nguồn bo và lắp đúng thẻ vừa ghi.",
        )
    )
    print(
        tr(
            "This trial needs an Omega2+ or Omega2S+ with 128 MiB RAM.",
            "Chỉ dùng cho Omega2+ hoặc Omega2S+ có RAM 128 MiB.",
        )
    )
    print(tr("Adapter", "Bộ chuyển"), port)
    if input(
        tr(
            "Press Enter to listen, or type q to cancel. ",
            "Nhấn Enter để bắt đầu chờ, hoặc gõ q để hủy. ",
        )
    ).strip():
        print(tr("Cancelled.", "Đã hủy."))
        return

    def progress(line):
        if line.startswith("Listening for physical"):
            print(
                tr(
                    "Listening. Hold SW_RST while switching on. Release after 2–3 seconds.",
                    "Đang nghe. Giữ SW_RST lúc cấp nguồn và thả sau 2–3 giây.",
                ),
                flush=True,
            )
        elif line.startswith("Read the kernel"):
            print(
                tr(
                    "Read kernel from the card. Checksum OK.",
                    "Đã đọc kernel từ thẻ và kiểm tra thành công.",
                ),
                flush=True,
            )
        elif line.startswith(
            (
                "RAM ",
                "Kermit ",
                "UART receiver",
                "Linux version",
                "SD diagnostic",
                "Starting the SD",
            )
        ):
            print(line, flush=True)
        elif "Persistent root" in line:
            print(
                tr(
                    "Debian is saving data on the microSD card.",
                    "Debian đang lưu dữ liệu trên thẻ microSD.",
                )
            )
        elif "Temporary RAM root" in line:
            print(
                tr(
                    "Temporary RAM session. Changes will be lost at power-off.",
                    "Đang chạy trong RAM. Tắt nguồn sẽ mất các thay đổi.",
                )
            )

    with (
        exclusive_uart(port) as fd,
        Link(progress, fd=fd) as link,
        open(os.devnull, "w") as sink,
    ):
        link.raw(ram_boot.UBOOT_RATE)
        link.workspace = work
        link.prefer_sd = True
        link.require_card = True
        link.require_memory = True
        ram_boot.watch(link, progress, sink, kernel)
    print(
        tr(
            "Serial port released. Join the Omega Wi-Fi, then open the setup guide.",
            "Đã trả cổng UART. Kết nối Wi-Fi Omega rồi mở hướng dẫn đăng nhập.",
        )
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--downloads",
        type=Path,
        default=Path.home() / "Downloads",
        help="Directory containing both original ZIP files",
    )
    parser.add_argument("--port", type=Path, help="macOS /dev/cu.* adapter")
    parser.add_argument(
        "--check", action="store_true", help="Offline check only. Never opens a device."
    )
    parser.add_argument(
        "--vi", action="store_true", help="Vietnamese startup instructions"
    )
    args = parser.parse_args(argv)
    if not args.check:
        require(sys.platform == "darwin", "One-time serial startup requires macOS.")
        require(os.geteuid() != 0, "Start this helper without sudo.")
        require(sys.stdin.isatty(), "Start from Terminal or Finder.")
    folder = args.downloads.expanduser()
    require(folder.is_dir(), "Choose your Downloads directory with --downloads")
    vi = args.vi or (os.environ.get("LANG", "").lower().startswith("vi"))
    if not args.check:
        port = choose_port(devices(), args.port)
        print("OmegaPI", TAG, PAIR_ID)
        print(
            "Kiểm tra các tệp ZIP. Sẽ tải tệp còn thiếu từ GitHub."
            if vi
            else "Checking ZIP files. Missing files will be downloaded from GitHub."
        )
    with tempfile.TemporaryDirectory(prefix="OmegaPI-") as temp:
        work = Path(temp)
        require(
            shutil.disk_usage(work).free >= 96 << 20,
            "Free 96 MiB for the temporary boot files.",
        )
        kernel = prepare(folder, work, download=not args.check)
        print("OmegaPI", TAG, PAIR_ID, "· SHA-256 OK")
        if not args.check:
            start(port, work, kernel, vi)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled. Do not hold Reset if OpenWrt is running.")
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
    ) as exc:
        if isinstance(exc, TimeoutError):
            sys.exit("UART timeout. Check the adapter, power and SW_RST timing.")
        sys.exit(f"OmegaPI stopped. {exc}")
