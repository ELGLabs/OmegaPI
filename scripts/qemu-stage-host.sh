#!/bin/bash
set -euo pipefail
exec qemu-system-mipsel -M malta -cpu 24Kf -m 256M -smp 1 -no-reboot -vga none -nographic -monitor none -nic none \
  -kernel build/vmlinux-malta -initrd build/stage-initrd.gz \
  -append "console=ttyS0,115200n8 panic=5 rdinit=/init" \
  -drive file=build/stage.ext4,format=raw,if=ide,index=0,cache=writeback \
  -drive file=build/export.ext4,format=raw,if=ide,index=1,cache=writeback
