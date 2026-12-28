#!/usr/bin/env python3
"""Validate the exact asset list and GitHub's upload digests before publication."""

import hashlib
import json
import re
import sys
from pathlib import Path

DOWNLOADS = {
    "OmegaPI-uboot.zip",
    "OmegaPI-persistent.img.zip",
    "OmegaPI-ram.img.zip",
    "OmegaPI-boot-kit.zip",
    "OmegaPI-sources.zip",
}


def verify(release, manifest):
    if not release["isDraft"]:
        raise ValueError("Release must still be a draft")
    expected = {"SHA256SUMS": hashlib.sha256(manifest).hexdigest()}
    for row in manifest.decode().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)", row)
        if not match or match[2] in expected:
            raise ValueError("Malformed or duplicate release asset")
        expected[match[2]] = match[1]
    archives = DOWNLOADS.copy()
    if "KERNEL_REVISION" in expected or "OmegaPI-update.zip" in expected:
        archives.update({"OmegaPI-start.zip", "OmegaPI-update.zip"})
        if not {"setup.html", "OmegaPI-console.tar.xz"} <= expected.keys():
            raise ValueError("Missing the offline setup guide or application")
    if {name for name in expected if name.endswith(".zip")} != archives:
        raise ValueError("Release archive names must stay consistent across tags")
    found = {asset["name"]: asset["digest"] for asset in release["assets"]}
    if (len(found) != len(release["assets"]) or
            found != {k: "sha256:" + v for k, v in expected.items()}):
        raise ValueError("Missing, unexpected or damaged release asset")
    print(f"GitHub verified all {len(expected)} release assets")


if __name__ == "__main__":
    verify(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]).read_bytes())
