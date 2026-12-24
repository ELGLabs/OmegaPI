#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Guest-only. Never drive a physical GPIO bank as part of this test.
set -eu
test "$(uname -r)" = 7.4.0-malta-test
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
omega gpio input 0
omega gpio direction 0
omega gpio set 0 1
test "$(omega gpio get 0)" = 1
gpioctl get 0 | grep -qx "Pin 0 is HIGH"
gpioctl dirout-low 0
fast-gpio read 0 | grep -qx "> Read GPIO0: 0"
test "$(omega gpio get 0)" = 0
fast-gpio get-direction 0 | grep -qx "> Get direction GPIO0: output"
fast-gpio set 0 1
test "$(omega gpio get 0)" = 1
gpioctl dirin 0
test "$(omega gpio direction 0)" = input
omega gpio release 0
test ! -d /sys/class/gpio/gpio0
omega gpio get 0
omega gpio direction 0
if gpioctl dirout-high 19 2>/dev/null; then exit 13; fi
if omega gpio set 11 1 2>/dev/null; then exit 14; fi
if fast-gpio set 9 1 2>/dev/null; then exit 15; fi
# There is no AVR in the simulator. Confirm a no-write probe returns
# through AVRDUDE's no-response path and releases all four ISP pins.
if omega arduino signature >/tmp/isp.log 2>&1; then exit 16; fi
grep -q "AVR device not responding" /tmp/isp.log
for pin in 15 16 17 19; do test ! -d "/sys/class/gpio/gpio$pin"; done
echo 0 > "$root/live"
echo GPIO-PASS
