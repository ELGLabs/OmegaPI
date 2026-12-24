#!/bin/bash
# Redistribute the two unmodified Ralink images together with their notice.
set -euo pipefail
mkdir -p build/firmware
cd build/firmware
rev=8ff5a5a13ace9dc7156bd53644243b30d9ef7df9
while read -r sha file; do
    test -s "$file" || curl --retry 4 -fsSL \
        "https://raw.githubusercontent.com/openwrt/mt76/$rev/firmware/$file" -o "$file"
    printf '%s  %s\n' "$sha" "$file" | shasum -a 256 -c -
done <<'HASHES'
77c0eb6b7915fdb17b328c1eff3d2074bff2025e88603ac59e01ffc07ba0b541 LICENSE
5a98fa66fd772cd260cc9ac8d170feaa372c3b8ed43c1c2241e99c61b3b73636 mt7628_e1.bin
09d62db432e6ed9b6a5ce295c7a279df4020f9e88120c62728dafc56ed7770b6 mt7628_e2.bin
HASHES
