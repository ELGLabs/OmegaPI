#!/bin/bash
set -eu
exec qemu-system-mipsel -M malta -cpu 24KEc -m 128M -smp 1 -no-reboot -vga none -nographic -monitor none -nic none \
  -kernel build/test-vmlinux-7.4-malta -append "console=ttyS0,115200n8 panic=5 rdinit=/init" \
  -drive file=build/qemu-ready.ext4,format=raw,if=ide,index=0,snapshot=on
