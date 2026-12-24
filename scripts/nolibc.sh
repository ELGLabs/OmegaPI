#!/bin/bash
set -euo pipefail
mipsel-linux-gnu-gcc -Os -G0 -mips32r2 -mabi=32 -msoft-float -mno-abicalls -fno-pic -no-pie -fno-stack-protector -fno-asynchronous-unwind-tables -fno-ident -nostdlib -static -nostdinc -I/linux/tools/include/nolibc -I/work/build -I/work/src -isystem /usr/mipsel-linux-gnu/include -isystem $(mipsel-linux-gnu-gcc -print-file-name=include) -include nolibc.h -Wall -Wextra -Wno-unused-parameter -Wl,--gc-sections,-s,--build-id=none -o "$1" "$2"
