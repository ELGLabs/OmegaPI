#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build Debian MIPS shared libraries without touching the host I2C bus.
set -euo pipefail
cd "$(dirname "$0")/.."
target=$(cd "$1" && pwd)
lib="$target/usr/lib"
headers="$target/usr/include"
mkdir -p "$lib" "$headers" "$target/usr/share/doc/omegapi"
install -m644 src/expansion/include/*.h "$headers/"
modules="$target/usr/lib/python3/dist-packages/OmegaExpansion"
mkdir -p "$modules" "$target/usr/local/sbin"
install -m644 src/OmegaExpansion/{AdcExp,Qwiic,_exp,oledExp,pwmExp,relayExp,onionI2C,onionSpi}.py "$modules/"
install -m755 src/expansion_cli.py "$target/usr/local/sbin/omega-expansion"
for alias in relay-exp pwm-exp oled-exp adc-exp power-dock2 qwiic-exp; do
    ln -s omega-expansion "$target/usr/local/sbin/$alias"
done
install -m644 src/expansion/COPYING "$target/usr/share/doc/omegapi/COPYING.expansion"
cd src/expansion
compile_library() {
    local name=$1 file=$2
    shift 2
    mipsel-linux-gnu-gcc -std=gnu11 -Os -fPIC -shared -Iinclude -Wall -Werror=return-type \
        -Wl,-z,relro,-z,now,-z,defs -Wl,-soname,"libonion$name.so" \
        -o "$lib/libonion$name.so" "$file.c" -L"$lib" -Wl,-rpath-link,"$lib" "$@" -lm
    mipsel-linux-gnu-strip --strip-unneeded "$lib/libonion$name.so"
}
compile_library debug onion-debug
compile_library i2c onion-i2c
compile_library mcp23008 onion-mcp23008-driver -lonioni2c -loniondebug
compile_library relayexp relay-exp -lonionmcp23008 -loniondebug
compile_library pwmexp pwm-exp -lonioni2c -loniondebug
compile_library oledexp oled-exp -lonioni2c
