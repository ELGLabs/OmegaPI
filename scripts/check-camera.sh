#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Use a test buffer and mock V4L2 ioctls. No video device or network is needed.
set -euo pipefail
cd /work
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
mipsel-linux-gnu-gcc -Wall -Wextra -Werror -Os -static -Wl,--wrap=ioctl \
    tests/camera-fixture.c -o "$temp/camera"
qemu-mipsel-static "$temp/camera" >"$temp/frames"
python3 - "$temp/frames" <<'PY'
import sys
from pathlib import Path

assert Path(sys.argv[1]).read_bytes() == bytes.fromhex("ffd8010203ffd9") * 3
print("V4L2 size, rate negotiation and frame limits passed on mipsel.")
PY
