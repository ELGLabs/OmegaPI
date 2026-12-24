"""Check Debian source names, versions and every referenced source file."""

import hashlib
import re
import sys
from pathlib import Path

wanted = set(Path(sys.argv[1]).read_text().strip().splitlines())
present = set()
for dsc in Path(".").glob("*.dsc"):
    content = dsc.read_text()
    name = re.search(r"^Source: (.+)$", content, re.MULTILINE)[1]
    version = re.search(r"^Version: (.+)$", content, re.MULTILINE)[1]
    present.add(f"{name}\t{version}")
    checks = re.search(r"^Checksums-Sha256:\n((?: [^\n]+\n)+)", content, re.MULTILINE)
    if not checks:
        raise SystemExit(f"No SHA-256 list for {dsc}")
    for row in checks[1].splitlines():
        expected, size, fname = row.split()
        path = Path(fname)
        if path.name != fname or not path.is_file() or path.stat().st_size != int(size):
            raise SystemExit(f"Invalid source file: {fname}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise SystemExit(f"Unexpected checksum for {fname}")
if not wanted or present != wanted:
    raise SystemExit(f"Unexpected source set: {wanted ^ present}")
print(f"Verified {len(present)} matching Debian source packages")
