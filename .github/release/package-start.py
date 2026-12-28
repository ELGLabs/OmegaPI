#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Pin the Mac launcher and offline setup guide to the finished release ZIPs."""

import hashlib
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = (
    "first_start.py", "kermit_omega.py", "payload.py", "ram_boot.py",
    "ram_uart.py", "serial_io.py", "uart_root.py", "uboot_bundle.py",
)


def pin(text, pattern, value, count=1):
    text, changed = re.subn(pattern, lambda m: value, text, flags=re.MULTILINE)
    if changed != count:
        raise ValueError(f"Expected {count} occurrences of {pattern!r}, got {changed}")
    return text


def fingerprint(path):
    with path.open("rb") as stream:
        return path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest()


def render(assets, tag):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Invalid release tag")
    header = (assets / "monitor-pair.h").read_text()
    match = re.search(r'^#define OMEGA_DEFAULT_ID "([a-f0-9]{16})"$', header, re.M)
    if not match:
        raise ValueError("Missing boot set ID")
    ident = match[1]
    launcher = (ROOT / "scripts/first_start.py").read_text()
    launcher = pin(launcher, r'^TAG = "v\d+\.\d+\.\d+"$', f'TAG = "{tag}"')
    launcher = pin(launcher, r'^PAIR_ID = "[0-9a-f]{16}"$', f'PAIR_ID = "{ident}"')
    for key, filename in (("BOOT", "OmegaPI-boot-kit.zip"), ("UBOOT", "OmegaPI-uboot.zip")):
        size, digest = fingerprint(assets / filename)
        launcher = pin(
            launcher,
            rf'^    {key}: \(\s*\d+,\s*"[0-9a-f]{{64}}",\s*\),$',
            f'    {key}: (\n        {size},\n        "{digest}",\n    ),',
        )
    guide = (ROOT / "docs/setup.html").read_text()
    guide = re.sub(r'\bv\d+\.\d+\.\d+\b', tag, guide)
    guide = guide.replace("/blob/main/docs/", f"/blob/{tag}/docs/")
    guide = pin(guide, r'(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])', ident, count=2)
    for mode in ("persistent", "ram"):
        filename = f"OmegaPI-{mode}.img.zip"
        size, digest = fingerprint(assets / filename)
        guide = pin(
            guide, rf'{mode}:\["{re.escape(filename)}",\d+,"[a-f0-9]{{64}}"\]',
            f'{mode}:["{filename}",{size},"{digest}"]',
        )
    return launcher, guide


def package(assets, tag):
    launcher, guide = render(assets, tag)
    files = {"scripts/" + n: (ROOT / "scripts" / n).read_bytes() for n in SCRIPTS}
    files["scripts/first_start.py"] = launcher.encode()
    files["setup.html"] = guide.encode()
    for name in ("Start OmegaPI.command", "LICENSE", "THIRD_PARTY.md", "docs/board-check.html"):
        files[name] = (ROOT / name).read_bytes()
    dest = assets / "OmegaPI-start.zip"
    with zipfile.ZipFile(dest, "x") as output:
        for name, body in files.items():
            entry = zipfile.ZipInfo("OmegaPI-start/" + name)
            entry.create_system = 3
            entry.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
            output.writestr(entry, body, compress_type=zipfile.ZIP_DEFLATED)
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(dest) as archive:
        archive.extractall(d)
        source = Path(d) / "OmegaPI-start/scripts/first_start.py"
        subprocess.run(
            [sys.executable, "-IB", str(source), "--check", "--downloads", str(assets.resolve())],
            check=True,
        )
    with (assets / "setup.html").open("xb") as stream:
        stream.write(guide.encode())


if __name__ == "__main__":
    package(Path(sys.argv[1]), sys.argv[2])
