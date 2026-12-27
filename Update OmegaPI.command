#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Run from the source ZIP or a folder with the verified application archive.
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then
    echo "Install Python 3.9 or later from https://www.python.org/downloads/macos/"
    exit 1
fi
if [[ -f OmegaPI-console.tar.xz || -f SHA256SUMS ]]; then
    exec python3 -IB scripts/console_update.py --folder . "$@"
fi
exec python3 -IB scripts/console_update.py "$@"
