#!/bin/bash
set -eu
cd /work
size=$(stat -c '%s' out/omega2s-7.4-ram.uImage)
mipsel-linux-gnu-gcc -Os -G0 -mips32r2 -mabi=32 -msoft-float -mno-abicalls -fno-pic -no-pie \
 -fno-stack-protector -ffreestanding -nostdlib -static -Wall -Werror -Wl,--build-id=none,-T,src/uboot-uart.ld \
 -DIMAGE_SIZE="$size" src/uboot-uart.c -o build/receiver.elf
mipsel-linux-gnu-objcopy -O binary -j .text build/receiver.elf out/uart-to-ram.bin
mipsel-linux-gnu-objdump -d build/receiver.elf >build/receiver.asm
mipsel-linux-gnu-readelf -h build/receiver.elf | grep 'Entry point address'
stat -c '%n %s' out/uart-to-ram.bin
cd out
sha256sum debian12-mipsel.sqfs omega2s-7.4-ram.uImage omega2s-128.dtb linux-7.4-omega.config packages.tsv uart-to-ram.bin >SHA256SUMS
