#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Add a small, self-contained update folder to the existing Actions boot kit."""

import hashlib
import re
import sys
import zipfile
from pathlib import Path

from console_update import ARCHIVE, verified

PROJECT = Path(__file__).resolve().parents[1]


def package(images):
    payload, sha, can_restore = verified(images)
    revision = (images / "REVISION").read_bytes()
    if not can_restore or not re.fullmatch(rb"[0-9a-f]{40}\n", revision):
        raise ValueError("Expected a verified development bundle and Git revision")
    files = {
        ARCHIVE: payload,
        "SHA256SUMS": f"{sha}  {ARCHIVE}\n".encode(),
        "REVISION": revision,
        "Update OmegaPI.command": (PROJECT / "Update OmegaPI.command").read_bytes(),
        "scripts/console_update.py": (PROJECT / "scripts/console_update.py").read_bytes(),
        "README.md": (PROJECT / "docs/update.md").read_bytes(),
        "LICENSE": (PROJECT / "LICENSE").read_bytes(),
        "THIRD_PARTY.md": (PROJECT / "THIRD_PARTY.md").read_bytes(),
    }
    dest = images / "OmegaPI-update.zip"
    with zipfile.ZipFile(dest, "x") as output:
        for name, data in files.items():
            item = zipfile.ZipInfo("OmegaPI-update/" + name)
            item.create_system = 3
            mode = 0o755 if name.endswith((".command", ".py")) else 0o644
            item.external_attr = (0o100000 | mode) << 16
            output.writestr(item, data)
    with zipfile.ZipFile(dest) as check:
        for name, data in files.items():
            if check.read("OmegaPI-update/" + name) != data:
                raise ValueError("Update ZIP mismatch")
    print(hashlib.sha256(dest.read_bytes()).hexdigest(), " " + dest.name)


if __name__ == "__main__":
    package(Path(sys.argv[1]))
