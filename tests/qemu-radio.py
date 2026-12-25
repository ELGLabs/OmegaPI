#!/usr/bin/env python3
"""Run the isolated wireless or GPIO test on a 128 MiB Malta guest."""

import os
import select
import subprocess
import time
import sys
from pathlib import Path

prompt = b"root@omegapi:~# "
radio_test = r"""
set -e
test -e /sys/devices/virtual/mac80211_hwsim || test -d /sys/module/mac80211_hwsim
iw dev
test -e /sys/class/net/wlan1
ip netns add peer
iw phy phy1 set netns name peer
ip netns exec peer ip link set lo up
ip netns exec peer ip link set wlan1 name wlan0
umask 077
# The test-only key is generated in the guest, never sent to the terminal.
head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' >/run/radio.key
omega wifi ap OmegaPI-Sim --channel 6 --password-stdin </run/radio.key
ip -br addr show ap0
# Keep the station's service state separate in the disposable guest.
sed 's,/run/omegapi,/run/omega-peer,g' /usr/local/sbin/omega >/tmp/peer.py
ip netns exec peer python3 /tmp/peer.py wifi connect OmegaPI-Sim --password-stdin </run/radio.key
ip netns exec peer ping -c 2 -W 5 192.168.77.1
ip netns exec peer python3 /tmp/peer.py wifi disconnect
omega wifi ap-stop
test ! -d /sys/class/net/ap0
test ! -f /run/omegapi/hostapd.conf
test ! -f /run/omega-peer/wpa_supplicant.conf
echo RADIO-PASS
"""
gpio = sys.argv[1:] == ["--gpio"]
if not gpio and sys.argv[1:]:
    sys.exit("Usage: tests/qemu-radio.py [--gpio]")
label = "GPIO" if gpio else "RADIO"
log_path = Path("build/gpio.log" if gpio else "build/radio.log")
test = Path("tests/gpio-sim.sh").read_text() if gpio else radio_test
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
        if not select.select([p.stdout], [], [], 1)[0]:
            continue
        data = os.read(p.stdout.fileno(), 4096)
        if not data:
            break
        log.write(data)
        buf.extend(data)
        for marker in markers:
            if marker in buf:
                buf.clear()
                return marker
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
        wait_for(prompt)
        send("stty -echo")
        wait_for(prompt)
        if gpio:
            send("cat > /tmp/omega-buses.py <<'PYBUS'")
            for line in Path("tests/omega-buses.py").read_text().splitlines():
                send(line)
                time.sleep(0.08)
            send("PYBUS")
            wait_for(prompt)
        send("cat > /tmp/rt <<'EOF'")
        for line in test.splitlines():
            send(line)
            time.sleep(0.08)
        send("EOF")
        wait_for(prompt)
        send(f"sh -ex /tmp/rt || echo {label}-FAILED")
        success = f"\n{label}-PASS".encode()
        ok = wait_for(
            success, f"\n{label}-FAILED".encode(), timeout=900 if gpio else 300
        )
        send("/sbin/reboot")
        if p.wait(timeout=90) or ok != success:
            raise RuntimeError(f"Simulated {label} test failed. See {log_path}")
        if gpio:
            print(
                "GPIO direction, values, compatibility and read-only Dock ISP checks passed"
            )
        else:
            print("Two virtual radios, WPA2, DHCP, ping and shutdown passed")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=10)
