#!/bin/bash
# Build into an isolated workspace. No serial port or board is required.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-kernel}" in
    kernel|all) mode=${1:-kernel} ;;
    *) echo "Usage: $0 {kernel|all}" >&2; exit 2 ;;
esac
for util in git gzip python3 shasum curl docker; do command -v "$util" >/dev/null; done
if [[ $mode = all ]]; then
    for program in qemu-system-mipsel node npm; do command -v "$program" >/dev/null; done
fi
mkdir -p build
src=$PWD
docker build -t omegapi-bookworm:local - <Dockerfile
docker build -t omegapi-linux:local - <Dockerfile.kernel
run=$(mktemp -d "$src/build/rebuild.XXXXXXXX")
printf 'Using isolated build directory %s\n' "$run"
cp -R scripts src tests "$run/"
mkdir -p "$run"/{out,build}
if [[ $mode = all ]]; then bash scripts/build-console.sh "$run/build"; fi
bash scripts/fetch-kernel.sh "$run/build"
cd "$run"
bash scripts/fetch-firmware.sh
guest() {
    docker run --rm -v "$run:/work" omegapi-linux:local "$@"
}
if [[ "$mode" = all ]]; then
    guest bash scripts/check-camera.sh
    guest bash scripts/prepare.sh
    guest bash scripts/qemu-stage.sh
    # Linux bind mounts keep root ownership. The unprivileged host emulator
    # needs write access only to these two new, disposable virtual disks.
    guest chown "$(id -u):$(id -g)" build/stage.ext4 build/export.ext4
    python3 scripts/bootstrap-guest.py
    guest bash -ec 'debugfs -R "dump /base.tar /work/build/base.tar" build/export.ext4; test -s build/base.tar; bash scripts/pack-root.sh; bash scripts/make-console-update.sh'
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
