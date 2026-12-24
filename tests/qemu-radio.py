#!/usr/bin/env python3
"""Two simulated radios in an offline Malta VM. No real RF, credentials or NICs."""

import os
import select
import subprocess
import time
from pathlib import Path

prompt = b"root@omegapi:~# "
test = r"""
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
    "-kernel",
    "build/vmlinux-malta",
    "-initrd",
    "build/radio-initrd.gz",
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
    raise TimeoutError("See build/radio.log")


def send(command):
    p.stdin.write(command.encode() + b"\r")
    p.stdin.flush()


with (
    Path("build/radio.log").open("wb", buffering=0) as log,
    subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as p,
):
    try:
        wait_for(prompt)
        send("stty -echo")
        wait_for(prompt)
        send("cat > /tmp/rt <<'EOF'")
        for line in test.splitlines():
            send(line)
            time.sleep(0.08)
        send("EOF")
        wait_for(prompt)
        send("sh -ex /tmp/rt || echo RADIO-FAILED")
        ok = wait_for(b"\nRADIO-PASS", b"\nRADIO-FAILED")
        send("/sbin/reboot")
        if p.wait(timeout=90) or ok != b"\nRADIO-PASS":
            raise RuntimeError("Simulated radio test failed. See build/radio.log")
        print("Two virtual radios, WPA2, DHCP, ping and shutdown passed")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=10)
