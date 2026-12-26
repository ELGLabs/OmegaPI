#!/usr/bin/env python3
"""Run the isolated wireless or GPIO test on a 128 MiB Malta guest."""

import os
import secrets
import select
import subprocess
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from guest_login import login

prompt = b"root@omegapi:~# "
gpio = sys.argv[1:] == ["--gpio"]
if not gpio and sys.argv[1:]:
    sys.exit("Usage: tests/qemu-radio.py [--gpio]")
label = "GPIO" if gpio else "RADIO"
log_path = Path("build/gpio.log" if gpio else "build/radio.log")
test = Path("tests/gpio-sim.sh").read_text() if gpio else Path("tests/radio-sim.sh").read_text()
kernel = (
    ["-kernel", "build/test-vmlinux-7.4-malta"]
    if gpio
    else ["-kernel", "build/vmlinux-malta", "-initrd", "build/radio-initrd.gz"]
)
args = [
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
    *kernel,
    "-append",
    "console=ttyS0,115200n8 panic=5 rdinit=/init",
    "-drive",
    "file=build/qemu-ready.ext4,format=raw,if=ide,index=0,snapshot=on",
]
buf = bytearray()


def wait_for(*markers, timeout=300):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for marker in markers:
            if marker in buf:
                del buf[:buf.index(marker) + len(marker)]
                return marker
        if not select.select([p.stdout], [], [], 1)[0]:
            continue
        data = os.read(p.stdout.fileno(), 4096)
        if not data:
            break
        if logging:
            log.write(data)
        buf.extend(data)
    raise TimeoutError(f"See {log_path}")


def send(command):
    p.stdin.write(command.encode() + b"\r")
    p.stdin.flush()


with (
    log_path.open("wb", buffering=0) as log,
    subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as p,
):
    try:
        logging = True
        wait_for(b"OMEGAPI-CHECK-END")
        logging = False
        first_key = login(wait_for, lambda line: send(line.decode("ascii")))
        logging = True
        send("stty -echo")
        wait_for(prompt)
        if gpio:
            send("cat > /tmp/omega-buses.py <<'PYBUS'")
            for line in Path("tests/omega-buses.py").read_text().splitlines():
                send(line)
                time.sleep(0.08)
            send("PYBUS")
            wait_for(prompt)
        if not gpio:
            send("cat > /tmp/console-peer.py <<'PYWEB'")
            for line in Path("tests/console-peer.py").read_text().splitlines():
                send(line)
                time.sleep(0.07)
            send("PYWEB")
            wait_for(prompt)
        send("cat > /tmp/rt <<'EOF'")
        for line in test.splitlines():
            send(line)
            time.sleep(0.08)
        send("EOF")
        wait_for(prompt)
        send(f"sh -ex /tmp/rt || echo {label}-FAILED")
        if not gpio:
            if wait_for(b"Guest web password: ", b"\nRADIO-FAILED") != b"Guest web password: ":
                raise RuntimeError("Web setup failed")
            logging = False
            send(first_key.decode("ascii"))
            wait_for(b"WEB-REQUESTS", timeout=50)
            logging = True
            if wait_for(b"\nCONSOLE-PASS", b"\nRADIO-FAILED", timeout=350) != b"\nCONSOLE-PASS":
                raise RuntimeError("HTTPS or terminal check failed")
            logging = True
            print("HTTPS, PAM, file operations and WebSocket terminal passed")
            if wait_for(b"\nSSH-SETUP", b"\nRADIO-FAILED") != b"\nSSH-SETUP":
                raise RuntimeError("AP setup failed")
            logging = False
            new_password = secrets.token_hex(18)
            wait_for(b"password: ", timeout=60)
            send("onioneer")
            wait_for(b"Current password:", timeout=60)
            send("onioneer")
            wait_for(b"New password:", timeout=60)
            send(new_password)
            wait_for(b"Retype new password:", timeout=60)
            send(new_password)
            wait_for(b"\nSSH-LOGIN", timeout=60)
            wait_for(b"password: ", timeout=60)
            send(new_password)
            wait_for(b"\nACCESS-OK", timeout=60)
            wait_for(b"\nSSH-COMPLETE", timeout=60)
            logging = True
            print("Interactive SSH password change and login passed")
            wait_for(b"\nAP-ROTATE", timeout=90)
            logging = False
            wifi_password = secrets.token_hex(16)
            for question in (b"WPA2 passphrase:", b"Repeat WPA2 passphrase:"):
                wait_for(question, timeout=45)
                send(wifi_password)
            wait_for(b"\nAP-CHANGED", timeout=45)
            wait_for(b"WPA2 passphrase:", timeout=45)
            send(wifi_password)
            if wait_for(b"\nAP-RECONNECTED", b"\nRADIO-FAILED", timeout=165) != b"\nAP-RECONNECTED":
                raise RuntimeError("New WPA2 passphrase did not reconnect")
            logging = True
            print("Changed the WPA2 passphrase and reconnected with DHCP")
        success = f"\n{label}-PASS".encode()
        ok = wait_for(
            success, f"\n{label}-FAILED".encode(), timeout=900 if gpio else 530
        )
        send("/sbin/reboot")
        if p.wait(timeout=90) or ok != success:
            raise RuntimeError(f"Simulated {label} test failed. See {log_path}")
        if gpio:
            print(
                "GPIO direction, values, compatibility and read-only Dock ISP checks passed"
            )
        else:
            print("AP, WPA2, DHCP, SSH, concurrent Wi-Fi, DNS, NAT and shutdown passed")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=10)
