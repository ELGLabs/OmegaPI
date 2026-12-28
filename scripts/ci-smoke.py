#!/usr/bin/env python3
"""Boot the generated SquashFS in a 128 MiB MIPS Malta guest without networking."""

import os
import select
import subprocess
import time
from pathlib import Path

from guest_login import login


def run():
    proc = subprocess.Popen(
        ["bash", "scripts/qemu-test-host.sh"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    console = bytearray()
    evidence = b""
    deadline = time.monotonic() + 330

    def expect(marker):
        while marker not in console:
            if time.monotonic() > deadline or any(
                msg in console
                for msg in (b"Kernel panic", b"OMEGAPI-ERROR", b"OMEGAPI-FALLBACK",
                            b"Login incorrect", b"USERSPACE-FAILED\r\n")
            ):
                raise RuntimeError(f"Guest failed waiting for {marker!r}")
            if not select.select([proc.stdout], [], [], 1)[0]:
                continue
            block = os.read(proc.stdout.fileno(), 4096)
            if not block:
                raise EOFError("Guest exited early")
            console.extend(block)
        data = bytes(console[:console.index(marker) + len(marker)])
        del console[:len(data)]
        return data

    def send(line):
        proc.stdin.write(line + b"\r")
        proc.stdin.flush()

    try:
        evidence = expect(b"OMEGAPI-CHECK-END")
        for marker in (
            b"OMEGAPI-IMAGE CRC and length OK",
            b"Debian release 12.",
            b"Architecture mipsel",
            b"PID 1 executable /usr/sbin/init",
            b"Carrier /dev/sda ext4 ro,noload",
            b"Root filesystem overlay",
            b"OMEGAPI-LOGIN",
        ):
            if marker not in evidence:
                raise RuntimeError(f"Missing boot evidence: {marker!r}")
        print("MIPS smoke test passed: Bookworm, mipsel, SysV PID 1, read-only carrier.")
        login(expect, send)
        # Only exercise service management here, on the disposable guest.
        # Keep the on-board omega-selftest safe for existing MQTT connections.
        send(
            b"mqtt_ready() { for i in $(seq 1 30); do "
            b"mosquitto_pub -h 127.0.0.1 -t omegapi/ready -n 2>/dev/null "
            b"&& return 0; sleep 1; done; return 1; }"
        )
        send(
            b"mqtt_stopped() { for i in $(seq 1 15); do "
            b"pidof mosquitto >/dev/null || return 0; sleep 1; done; return 1; }"
        )
        for action in (b"reload", b"restart", b"try-restart", b"stop", b"start"):
            check = b"mqtt_stopped" if action == b"stop" else b"mqtt_ready"
            send(
                b"/etc/init.d/mosquitto " + action + b" && " + check
                + b" && echo MQTT-" + action + b"-'OK' || echo USERSPACE-'FAILED'"
            )
            expect(b"MQTT-" + action + b"-OK")
        print("MQTT reload, restart, try-restart, stop and start passed.")
        # Give the Python and hardware checks their own budget on slow hosts.
        deadline = time.monotonic() + 330
        send(b"omega-selftest || echo USERSPACE-'FAILED'")
        expect(b"OMEGAPI-USERSPACE-OK")
        print("Bookworm first login, hardware tools and Python bindings passed.")
        send(b"/sbin/reboot")
        if proc.wait(timeout=100):
            raise RuntimeError("The guest failed to shut down cleanly")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        Path("build/smoke.log").write_bytes(
            evidence or bytes(console).split(b"OMEGAPI-CHECK-END")[0]
        )


if __name__ == "__main__":
    run()
