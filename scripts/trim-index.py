#!/usr/bin/env python3
"""Limit the offline guest's dpkg predependency scans to downloaded packages."""

from pathlib import Path
import re

db = Path("root/debootstrap")
names = set((db / "base").read_bytes().split() + (db / "required").read_bytes().split())
(index,) = Path("root/var/lib/apt/lists").glob("*_main_binary-mipsel_Packages")
kept = {}
for stanza in index.read_bytes().split(b"\n\n"):
    package = re.search(rb"^Package: (\S+)$", stanza, re.M)
    if package and package[1] in names:
        kept[package[1]] = stanza
if names != set(kept):
    raise ValueError(f"Packages missing from the downloaded index: {names - set(kept)}")
# Only the throwaway stage disk sees this shorter list. Both the release
# signatures and package hashes were verified in debootstrap's first stage.
# No lists or cached .debs are exported to the final system.
index.write_bytes(b"\n\n".join(kept.values()) + b"\n\n")
print(f"Offline package index contains {len(kept)} entries")
