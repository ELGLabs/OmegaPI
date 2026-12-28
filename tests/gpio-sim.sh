#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Guest-only. Never drive a physical GPIO bank as part of this test.
set -eu
test "$(uname -r)" = 7.4.0-malta-test
grep -q '^/dev/zram0[[:space:]]' /proc/swaps
test "$(cat /sys/block/zram0/disksize)" = 33554432
omega-memory
test "$(wc -l </proc/swaps)" -eq 2
echo ZRAM-PASS
mkdir -p /sys/kernel/config
test -d /sys/kernel/config/gpio-sim || mount -t configfs configfs /sys/kernel/config
root=/sys/kernel/config/gpio-sim/gpio-device
mkdir "$root"
mkdir "$root/gpio-bank0"
echo 32 > "$root/gpio-bank0/num_lines"
echo 1 > "$root/live"
gpiodetect
test "$(cat "$root/gpio-bank0/chip_name")" = gpiochip0
test "$(cat /sys/class/gpio/gpiochip0/label)" = 10000600.gpio-bank0
w1=/sys/kernel/omegapi_w1/gpio
test "$(cat "$w1")" = off
if echo 19 >"$w1" 2>/dev/null; then exit 22; fi
if echo 14 >"$w1" 2>/dev/null; then exit 23; fi
echo 35 >/sys/class/gpio/export
if echo 35 >"$w1" 2>/dev/null; then exit 24; fi
echo 35 >/sys/class/gpio/unexport
omega w1 attach 35
test "$(cat "$w1")" = 35
test "$(omega w1 status)" = 35
test -e /sys/bus/w1/devices/w1_bus_master1/w1_master_slave_count
if echo 36 >"$w1" 2>/dev/null; then exit 25; fi
if echo 35 >/sys/class/gpio/export 2>/dev/null; then exit 26; fi
omega w1 off
test "$(cat "$w1")" = off
echo 35 >/sys/class/gpio/export
echo 35 >/sys/class/gpio/unexport
if dmesg | grep -E 'WARNING:|BUG:|enforced open drain'; then exit 27; fi
echo W1-GPIO-PASS
python3 -B /tmp/omega-buses.py
omega gpio input 0
omega gpio direction 0
omega gpio set 0 1
test "$(omega gpio get 0)" = 1
gpioctl get 0 | grep -qx "Pin 0 is HIGH"
gpioctl dirout-low 0
fast-gpio read 0 | grep -qx "> Read GPIO0: 0"
test "$(omega gpio get 0)" = 0
fast-gpio get-direction 0 | grep -qx "> Get direction GPIO0: output"
fast-gpio -u read 0 | python3 -c 'import sys,json; assert json.load(sys.stdin)==dict(cmd="Read",pin=0,val="0")'
test -z "$(fast-gpio -q get-direction 0)"
fast-gpio -u set 0 1 | python3 -c 'import sys,json; assert json.load(sys.stdin)==dict(cmd="Set",pin=0,val="1")'
test "$(omega gpio get 0)" = 1
fast-gpio set 0 1
test "$(omega gpio get 0)" = 1
gpioctl dirin 0
test "$(omega gpio direction 0)" = input
ubus call onion gpio '{"command":"get-direction","params":{"gpio":"0"}}' | grep -F '"direction": "input"'
ubus call onion gpio '{"command":"set-direction","params":{"gpio":0,"value":"output"}}' | grep -F '"direction": "output"'
ubus call onion gpio '{"command":"set","params":{"gpio":0,"value":1}}' | grep -F '"value": "1"'
ubus call onion fast-gpio '{"command":"read","params":{"gpio":0}}' | grep -F '"val": "1"'
if ubus call onion gpio '{"command":"set-direction","params":{"gpio":"19","value":"output"}}' 2>/dev/null; then exit 32; fi
omega gpio release 0
test ! -d /sys/class/gpio/gpio0
# Request interrupts through libgpiod. Let gpio-sim drive both edges.
set -- /sys/devices/platform/gpio-sim.*/gpiochip0/sim_gpio2/pull
test "$#" = 1 && test -f "$1"
pull=$1
echo pull-down >"$pull"
# Importing the GPIO bindings can take more than ten seconds on a busy
# emulated CPU. Wait for line ownership before driving either edge.
gpioIrq 2 --count 2 --timeout 120 -j >/tmp/watch-events &
watch=$!
for i in $(seq 1 60); do
    kill -0 "$watch" || { wait "$watch"; exit 36; }
    if gpioinfo gpiochip0 | grep -q 'omega-watch'; then break; fi
    sleep 1
done
gpioinfo gpiochip0 | grep 'omega-watch'
if omega gpio set 2 1 2>/dev/null; then exit 34; fi
if omega dock set expansion --confirm 2>/dev/null; then exit 35; fi
omega gpio direction 0
echo pull-up >"$pull"
for i in $(seq 1 60); do test -s /tmp/watch-events && break; sleep .1; done
echo pull-down >"$pull"
wait "$watch"
python3 - <<'PY'
import json
with open("/tmp/watch-events") as stream:
    up, down = map(json.loads, stream)
assert up["pin"] == down["pin"] == 2
assert (up["edge"], up["value"]) == ("rising", 1)
assert (down["edge"], down["value"]) == ("falling", 0)
assert 0 < up["timestamp_ns"] <= down["timestamp_ns"]
PY
omega gpio watch 2 --edge rising --timeout 1 -j >/tmp/no-events
test ! -s /tmp/no-events
test ! -d /sys/class/gpio/gpio2
echo GPIO-IRQ-PASS
fast-gpio pwm 14 5 50
test -e /run/omegapi/soft-pwm-14
python3 - <<'PY'
import time
from pathlib import Path
pin = Path("/sys/class/gpio/gpio14/value")
seen = set()
for i in range(100):
    seen.add(pin.read_text().strip())
    if seen == {"0", "1"}:
        break
    time.sleep(0.02)
assert seen == {"0", "1"}, seen
PY
fast-gpio set 14 0
test ! -e /run/omegapi/soft-pwm-14
test "$(cat /sys/class/gpio/gpio14/value)" = 0
omega gpio release 14
test ! -d /sys/class/gpio/gpio14
echo SOFTWARE-PWM-PASS
omega gpio get 0
omega gpio direction 0
if gpioctl dirout-high 19 2>/dev/null; then exit 13; fi
if omega gpio set 11 1 2>/dev/null; then exit 14; fi
if fast-gpio set 9 1 2>/dev/null; then exit 15; fi
test "$(omega dock get)" = arduino-2
if power-dock -q2 2>/dev/null; then exit 29; fi
if expled 0xff0000 2>/dev/null; then exit 30; fi
omega dock set expansion --confirm
expled 0xff0000
test "$(cat /sys/class/gpio/gpio17/value)" = 0
test "$(cat /sys/class/gpio/gpio16/value)" = 1
test "$(cat /sys/class/gpio/gpio15/value)" = 1
if omega dock set arduino-2 --confirm 2>/dev/null; then exit 31; fi
expled release
omega dock set power-2 --confirm
power-dock -q2
if gpioctl dirout-high 16 2>/dev/null; then exit 32; fi
omega dock set arduino-2 --confirm
echo DOCK-PROFILE-PASS
# The simulated AVR starts disconnected. Confirm a no-write probe returns
# through AVRDUDE's no-response path and releases all four ISP pins.
if omega arduino signature >/tmp/isp.log 2>&1; then exit 16; fi
grep -q "AVR device not responding" /tmp/isp.log
for pin in 15 16 17 19; do test ! -d "/sys/class/gpio/gpio$pin"; done
# Connect the test-only ISP model and then select a wrong signature.
for pin in 31 30; do echo "$pin" >/sys/class/gpio/export; done
echo high >/sys/class/gpio/gpio31/direction
echo high >/sys/class/gpio/gpio30/direction
if omega arduino signature >/tmp/wrong.log 2>&1; then exit 17; fi
grep -qi '0x1e9514' /tmp/wrong.log
echo low >/sys/class/gpio/gpio30/direction
arduino-dock signature >/tmp/good.log 2>&1 || { cat /tmp/good.log; exit 18; }
grep -qi '0x1e950f' /tmp/good.log
printf '%s\n' ':10000000000102030405060708090A0B0C0D0E0F78' ':00000001FF' >/tmp/dock.hex
# AVRDUDE trims erased trailing flash. Validate its full read against an
# independent Intel HEX record, then use its result as verify input.
omega arduino backup /tmp/backup.hex 2>/tmp/backup.log || { tail -8 /tmp/backup.log; exit 19; }
sed 's/\r$//' /tmp/backup.hex >/tmp/actual.hex
cmp /tmp/dock.hex /tmp/actual.hex
omega arduino verify /tmp/backup.hex
if omega arduino backup /tmp/backup.hex >/dev/null 2>&1; then exit 21; fi
echo AVR-ISP-PASS
for pin in 15 16 17 19; do test ! -d "/sys/class/gpio/gpio$pin"; done
for pin in 31 30; do echo "$pin" >/sys/class/gpio/unexport; done
if dmesg | grep -q 'Omega-ISP unexpected'; then exit 20; fi
echo 0 > "$root/live"
echo GPIO-PASS
