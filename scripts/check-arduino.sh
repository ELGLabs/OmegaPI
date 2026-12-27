#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Compile the optional sketch without opening a serial port or using AVRDUDE.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -le 1 ]] || exit 2
case ${1:-} in
    ""|--simulate) ;;
    *) echo "Usage: $0 [--simulate]" >&2; exit 2 ;;
esac
core=/usr/share/arduino/hardware/arduino/avr
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
flags=(-mmcu=atmega328p -DF_CPU=16000000UL -DARDUINO=10819 -DARDUINO_AVR_UNO
       -I"$core/cores/arduino" -I"$core/variants/standard" -Os -ffunction-sections -fdata-sections)
for name in wiring wiring_digital wiring_analog hooks; do
    avr-gcc "${flags[@]}" -std=gnu11 -c "$core/cores/arduino/$name.c" -o "$tmp/$name.o"
done
for name in main HardwareSerial HardwareSerial0 Print Stream; do
    avr-g++ "${flags[@]}" -std=gnu++11 -fno-exceptions -c "$core/cores/arduino/$name.cpp" -o "$tmp/$name.o"
done
avr-g++ "${flags[@]}" -std=gnu++11 -fno-exceptions -Wall -Werror -x c++ \
    -c examples/OmegaDockGPIO/OmegaDockGPIO.ino -o "$tmp/sketch.o"
avr-g++ -mmcu=atmega328p -Os -Wl,--gc-sections "$tmp/"*.o -o "$tmp/sketch.elf"
avr-size --format=avr --mcu=atmega328p "$tmp/sketch.elf"
if [[ ${1:-} == --simulate ]]; then
    avr-objcopy -O binary -R .eeprom "$tmp/sketch.elf" "$tmp/sketch.bin"
    node tests/avr/fixture.cjs "$tmp/sketch.bin"
fi
