#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/check-artifacts.py
python3 -m unittest discover -s tests 2>&1 | sed '/\[OmegaPI\]/d; /^\r*$/d'
for item in scripts/*.sh; do bash -n "$item"; done
sh -n tests/radio-sim.sh
sh -n tests/gpio-sim.sh
sh -n src/omega-memory
# A compiler container may own __pycache__. Syntax checks never need to write it.
python3 -B - <<'PYTHON'
from pathlib import Path

for name in ("src/omega_usb.py", "src/omega_network.py", "src/omega_compat.py", "src/onion.py", "scripts/install-console.py", "tests/console-peer.py"):
    compile(Path(name).read_bytes(), name, "exec")
PYTHON
for item in src/console src/rc.local src/second-stage src/qemu-init src/omega-selftest src/omega-first-boot src/omega-ssh src/omega-mdns src/omega-usb-watch; do sh -n "$item"; done
(cd out && shasum -a 256 -c SHA256SUMS)
