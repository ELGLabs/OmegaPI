#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Launch from the extracted OmegaPI source folder on macOS.
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then
  echo 'Install Python 3.9 or later from https://www.python.org/downloads/macos/'
  exit 1
fi
exec python3 -IB scripts/first_start.py "$@"
