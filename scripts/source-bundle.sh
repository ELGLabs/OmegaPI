#!/bin/bash
# Fetch source archives matching the packages actually installed in the target.
set -euo pipefail
cd /work
test -s out/source-packages.tsv
temp=$(mktemp -d /tmp/debian-src.XXXXXXXX)
cd "$temp"
chown _apt "$temp"
mirror=${DEBIAN_MIRROR:-https://deb.debian.org/debian}
printf 'deb-src [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] %s bookworm main\n' "$mirror" >/etc/apt/omega-sources.list
opts=(-o Dir::Etc::sourcelist=/etc/apt/omega-sources.list -o Dir::Etc::sourceparts=- -o Acquire::Retries=4)
apt-get "${opts[@]}" update
packages=()
while IFS=$'\t' read -r name version; do
    [[ $name =~ ^[a-z0-9][a-z0-9.+-]+$ && -n "$version" ]]
    packages+=("$name=$version")
done </work/out/source-packages.tsv
apt-get "${opts[@]}" source --download-only --only-source "${packages[@]}"
python3 /work/scripts/verify-sources.py /work/out/source-packages.tsv
sha256sum -- * > SHA256SUMS
tar -cf /work/build/debian-sources.tar .
