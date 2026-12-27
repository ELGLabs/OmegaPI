"""Wait for the physical boot menu. Only RAM load and boot are supported."""

import re
import sys
import time
import traceback

from payload import carrier_name
from serial_io import ROOT, Link

UBOOT_RATE = 119048  # 40 MHz / 16 / floor(40 MHz / 16 / 115200)
from kermit_omega import LOAD, send_kermit, verify_image

MENU = rb"\[\s*1\s*\]\s*:\s*Start command line mode\."
UBOOT = rb"(?:^|[\r\n])(?:Omega2|MT7628) # ?"
OPENWRT = rb"Please press Enter to activate this console|[Oo]nion Enhanced MT7688 WiFi|root@Omega-[0-9A-Fa-f]{4}:/#"
KERNEL = ROOT / "out/omega2s-7.4-ram.uImage"


def emit(msg):
    print("\r\n[OmegaPI] " + msg + "\r", file=sys.stderr, flush=True)


def save_console(t, data):
    # Avoid storing network identifiers or unrelated console scrollback.
    for line in data.decode("utf-8", "replace").splitlines():
        if re.search(
            r"(?i)(password|passphrase|wpa|ssid|secret|mac address|ethaddr|token|api_key)",
            line,
        ):
            continue
        line = re.sub(r"(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", "[mac]", line)
        if line.strip():
            print(line[:280], file=t, flush=True)


def ram(link, log, trace, data):
    log("Command line detected. Image has matching SHA256 and CRC.")
    link.send(b"help loadb\r")
    helptext = link.read_to(UBOOT, 7)
    save_console(trace, helptext)
    if b"Unknown command 'loadb'" in helptext:
        from ram_uart import read_sd, receive

        if not (getattr(link, "prefer_sd", False) or "--sd" in sys.argv) or not read_sd(link, log, data):
            receive(link, log, data)
    else:
        if not re.search(
            rb"loadb\s*[-:]|[Kk]ermit|load binary file over serial line", helptext
        ):
            raise RuntimeError("loadb not present in help")
        link.send(b"help bootm\r")
        boothelp = link.read_to(UBOOT, 7)
        save_console(trace, boothelp)
        if not re.search(rb"bootm\s*[-:]|boot application image", boothelp):
            raise RuntimeError("bootm unsupported")
        link.send(f"loadb {LOAD:x}\r".encode())
        hdr = link.read_to(
            rb"(?:Ready for binary[^\r\n]*\d+ bps[^\r\n]*[\r\n]|(?:Omega2|MT7628) # )",
            8,
        )
        save_console(trace, hdr)
        if b"82000000" not in hdr or b"115200 bps" not in hdr:
            raise RuntimeError("Unexpected load address or speed")
        log("Loading kernel into RAM via Kermit at 115200 baud")
        emit("LOADB 0x82000000 - RAM ONLY. Please keep UART connected.")
        n = send_kermit(link, data, log)
        reply = link.read_to(UBOOT, 10)
        save_console(trace, reply)
        if not re.search(
            rb"Total Size\s*=\s*0x[0-9A-Fa-f]+\s*=\s*"
            + str(len(data)).encode()
            + rb" Bytes",
            reply,
        ) or not re.search(rb"Start Addr\s*=\s*0x82000000", reply):
            raise RuntimeError("U-Boot did not confirm byte count and address")
        log(
            "Received correct length. Booting from verified RAM address, Kermit retries="
            + str(n)
        )
    link.send(f"bootm {LOAD:x}\r".encode())
    # Booting the new kernel leaves the original SPI contents untouched.
    deadline = time.monotonic() + 155
    seen = b""
    while time.monotonic() < deadline:
        try:
            line = link.read_to(rb"\n|root@omegapi:[^\r\n]{0,60}# |Omega2 # ", 3)
        except TimeoutError:
            continue
        seen += line
        save_console(trace, line)
        if b"Starting kernel" in line:
            link.raw()
            log("Returning to 115200 for Linux UART0")
        if (
            b"OMEGAPI-" in line
            or b"Linux version" in line
            or b"Bad Data" in line
            or b"Kernel panic" in line
        ):
            log(line.decode(errors="replace").strip()[:160])
        if b"OMEGAPI-UART-RX " in line:
            if getattr(link, "require_card", False):
                raise RuntimeError("The boot image cannot find the matching microSD card. Check the card and power.")
            from uart_root import send_root

            send_root(link, line, log)
            deadline = time.monotonic() + 180
            continue
        persistent = b"Debian ext4 persistent root" in seen
        login = b"OMEGAPI-LOGIN" in seen
        if b"OMEGAPI-CHECK-END" in seen and (login or persistent or b"root@omegapi:" in line):
            for v in [
                b"7.4.0-omegapi",
                b"PID 1 executable /usr/sbin/init",
                b"Debian release 12.",
                b"Architecture mipsel",
            ]:
                if v not in seen:
                    raise RuntimeError("Incomplete boot evidence " + repr(v))
            if not any(
                source in seen
                for source in (
                    b"Carrier /dev/mmcblk0p1 ext4 ro,noload",
                    b"Carrier UART tmpfs",
                )
            ):
                raise RuntimeError("Unknown root device")
            log("DEBIAN-BOOT-OK")
            log("Persistent root on microSD" if persistent else "Temporary RAM root")
            if login or persistent:
                emit("Debian 12 is running. Use the UART login.")
                return
            emit("Debian 12 is running. The serial console is yours.")
            link.send(b"\r")
            return
        if (
            b"OMEGAPI-ERROR" in line
            or b"Kernel panic" in line
            or b"Bad Magic" in line
            or b"Bad Data CRC" in line
            or b"Omega2 # " in line
        ):
            raise RuntimeError("Kernel boot stopped. See board log.")
        if re.search(OPENWRT, line):
            raise RuntimeError("Stock OpenWrt booted instead")
    raise RuntimeError("Timeout watching kernel")


def watch(link, log, trace, data, seconds=600):
    log("Listening for physical SW_RST boot menu")
    emit("Waiting for the physical boot menu. Do not type in this terminal.")
    end = time.monotonic() + seconds
    recent = b""
    memory = None

    def check_memory():
        if memory is not None and memory != 128:
            raise RuntimeError(
                f"Detected {memory} MiB. This image requires 128 MiB RAM."
            )
        if memory is None and getattr(link, "require_memory", False):
            raise RuntimeError(
                "No 128 MiB DRAM line. Check the board model and listen before power-on."
            )

    while time.monotonic() < end:
        try:
            line = link.read_to(rb"\n|(?:Omega2|MT7628) # ", 2)
        except TimeoutError:
            if re.search(MENU, link.buf):
                line, link.buf = link.buf, b""
            else:
                continue
        recent = (recent + line)[-6000:]
        save_console(trace, line)
        size = re.search(rb"(?im)^[ \t]*DRAM:[ \t]*(\d{1,5})[ \t]*Mi?B[ \t]*\r?$", line)
        if size:
            memory = int(size[1])
        if b"System halted" in line or b"Power down" in line or b"Power down." in line:
            memory = None
            recent = b""
            log("STOCK-HALTED")
            link.raw(UBOOT_RATE)
            emit(
                "System halted. Disconnect board power only. Leave USB serial connected."
            )
        if b"Please select option" in line:
            emit("Release SW_RST now.")
            log("U-Boot is starting")
        if re.search(MENU, recent) and b"Please select option" in recent:
            check_memory()
            link.send(b"1")
            emit("Release SW_RST. Bootloader menu option 1 selected.")
            prompt = link.read_to(UBOOT, 12)
            save_console(trace, prompt)
            if b"Command Line" not in prompt and b"U-Boot 1." not in prompt:
                raise RuntimeError("Missing CLI confirmation")
            return ram(link, log, trace, data)
        if re.search(UBOOT, recent) and b"U-Boot 1." in recent:
            check_memory()
            return ram(link, log, trace, data)
        if (
            b"Linux version 4.14." in line
            or b"Please press Enter to activate this console" in line
        ):
            emit("Stock OpenWrt started, no bootloader commands sent.")
            raise RuntimeError("No menu. Stock system started.")
    raise TimeoutError("No bootloader menu while listening")


def main():
    stamp = time.strftime("%Y%m%d-%H%M%S")
    logfile = ROOT / "build/board-boot.log"
    with (
        open(logfile, "a", buffering=1) as progress,
        open(ROOT / f"build/serial-{stamp}.log", "x", buffering=1) as trace,
    ):

        def log(msg):
            print(time.strftime("%F %T"), msg, file=progress, flush=True)

        log("UART log " + trace.name)
        try:
            data = verify_image(KERNEL)
            with Link(log) as link:
                if sys.argv[1] == "halt-watch":
                    link.shell("")
                    name = carrier_name(
                        (ROOT / "out/rootfs.sha256").read_text().split()[0]
                    )
                    reply = link.shell(
                        f'cat /tmp/sysinfo/model; grep " /overlay ext4 " /proc/mounts; sha256sum /overlay/omegapi-bookworm/{name}',
                        90,
                    )
                    checksum = (
                        (ROOT / "out/rootfs.sha256").read_text().split()[0].encode()
                    )
                    if (
                        b"Onion Omega2+" not in reply
                        or b"/dev/mmcblk0p1 /overlay ext4 rw" not in reply
                        or checksum not in reply
                    ):
                        raise RuntimeError("Board check failed, will not halt")
                    log("Root image and hardware checked. Requesting orderly halt")
                    link.send(b"sync && halt\r")
                    watch(link, log, trace, data)
                elif sys.argv[1] == "watch":
                    link.raw(UBOOT_RATE)
                    watch(link, log, trace, data)
                elif sys.argv[1] == "prompt":
                    link.raw(UBOOT_RATE)
                    time.sleep(0.1)
                    link.send(b"\r")
                    reply = link.read_to(UBOOT, 5)
                    save_console(trace, reply)
                    ram(link, log, trace, data)
                else:
                    raise ValueError("halt-watch, watch or prompt")
        except Exception:
            traceback.print_exc(file=progress)
            log("STOPPED")
            emit("UART monitor stopped. See build/board-boot.log.")


if __name__ == "__main__":
    main()
