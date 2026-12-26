#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/check-artifacts.py
python3 -m unittest discover -s tests 2>&1 | sed '/\[OmegaPI\]/d; /^\r*$/d'
for item in scripts/*.sh; do bash -n "$item"; done
sh -n tests/radio-sim.sh
python3 -B -m py_compile src/omega_network.py src/onion.py scripts/install-console.py tests/console-peer.py
for item in src/console src/rc.local src/second-stage src/qemu-init src/omega-selftest src/omega-first-boot src/omega-ssh; do sh -n "$item"; done
(cd out && shasum -a 256 -c SHA256SUMS)
