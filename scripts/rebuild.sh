#!/bin/bash
# Build into an isolated workspace. No serial port or board is required.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-kernel}" in
    kernel|all) mode=${1:-kernel} ;;
    *) echo "Usage: $0 {kernel|all}" >&2; exit 2 ;;
esac
for util in python3 shasum curl docker; do command -v "$util" >/dev/null; done
if [[ $mode = all ]]; then command -v qemu-system-mipsel >/dev/null; fi
mkdir -p build
src=$PWD
cache=build/linux-7.4.tar.xz
if [ ! -f "$cache" ]; then
    curl --retry 3 -fLSs 'https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.4.tar.xz' -o "$cache.partial"
    mv "$cache.partial" "$cache"
fi
printf '%s  %s\n' '59e4a4492710120c2bbbb4308a230137d40e5c3addfda656ef443153f02c5db6' "$cache" | shasum -a 256 -c -
docker build -t omegapi-bookworm:local - <Dockerfile
docker build -t omegapi-linux:local - <Dockerfile.kernel
run=$(mktemp -d "$src/build/rebuild.XXXXXXXX")
printf 'Using isolated build directory %s\n' "$run"
cp -R scripts src patches tests "$run/"
cd "$run"
mkdir -p out build
bash scripts/fetch-firmware.sh
guest() {
    docker run --rm -v "$run:/work" -v "$src/$cache:/linux-source.tar.xz:ro" omegapi-linux:local "$@"
}
if [[ "$mode" = all ]]; then
    guest bash scripts/prepare.sh
    guest bash scripts/qemu-stage.sh
    # Linux bind mounts keep root ownership. The unprivileged host emulator
    # needs write access only to these two new, disposable virtual disks.
    guest chown "$(id -u):$(id -g)" build/stage.ext4 build/export.ext4
    python3 scripts/bootstrap-guest.py
    guest bash -ec 'debugfs -R "dump /base.tar /work/build/base.tar" build/export.ext4; test -s build/base.tar; bash scripts/pack-root.sh'
else
    (cd "$src/out" && shasum -a 256 -c rootfs.sha256)
    cp "$src/out/"{debian12-mipsel.sqfs,packages.tsv,rootfs.sha256} out/
fi
if [[ "$mode" = all ]]; then
    guest env SMOKE=1 bash scripts/images.sh
    python3 scripts/ci-smoke.py
    guest bash scripts/qemu-radio.sh
    python3 tests/qemu-radio.py
else
    guest bash scripts/images.sh
fi
bash scripts/verify-local.sh
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
    printf 'workdir=%s\n' "${run#"$src"/}" >>"$GITHUB_OUTPUT"
fi
printf 'New images are in %s/out. The originals have not been overwritten.\n' "$run"
