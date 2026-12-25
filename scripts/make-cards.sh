#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build both MBR images from the checked artifact set. No block device needed.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 022
test ! -e build/cards
for key in MSDOS_PARTITION EXT4_FS; do
    grep -qx "CONFIG_$key=y" out/linux-7.4-omega.config
done
bash scripts/make-disk-root.sh SD2 1536
python3 scripts/sd_card.py
if [[ -n "${DISK_OWNER:-}" ]]; then
    [[ "$DISK_OWNER" =~ ^[0-9]+:[0-9]+$ ]]
    chown "$DISK_OWNER" build/cards build/cards/*.img build/cards/monitor-pair.h
fi
