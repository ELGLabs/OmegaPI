FROM debian:bookworm-slim
RUN dpkg --add-architecture mipsel && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates debootstrap debian-archive-keyring gcc-mipsel-linux-gnu libc6-dev-mipsel-cross \
  qemu-user-static e2fsprogs xz-utils file cpio busybox-static:mipsel python3 \
  make curl xxd binutils-mipsel-linux-gnu && apt-get clean
WORKDIR /work
