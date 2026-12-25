#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Use a fresh /linux or /sim in the build container.
set -euo pipefail
test ! -e Makefile || { echo "Kernel build directory is not empty" >&2; exit 1; }
cmp /work/scripts/linux.commit /work/build/KERNEL_REVISION
(cd /work/build && sha256sum -c linux-omegapi.tar.gz.sha256)
python3 - <<'PY'
import tarfile
from pathlib import Path

expected = Path("/work/scripts/linux.commit").read_text().strip()
with tarfile.open("/work/build/linux-omegapi.tar.gz", "r:gz") as source:
    if source.pax_headers.get("comment") != expected:
        raise SystemExit("Source archive does not match the pinned kernel commit")
PY
tar --strip-components=1 -xf /work/build/linux-omegapi.tar.gz
test -s arch/mips/configs/omegapi_defconfig
test -s arch/mips/configs/omegapi_malta_defconfig
