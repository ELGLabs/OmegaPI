# A writable Debian root on a separate partition

Use this option to keep installed packages, settings and application files over reboot. It works with the stock bootloader's RAM trial and the experimental SD-first bootloader. It does not change which bootloader runs at power-on.

| Component | Location |
| --- | --- |
| Kernel and fallback SquashFS | The [usual SD carrier](boot.md) on partition 1 |
| Optional selector | Alongside the SquashFS, with an additional `.root` suffix |
| Writable Debian filesystem | First partition of a separate USB disk (`/dev/sda1`) or a dedicated second SD partition (`/dev/mmcblk0p2`) |
| Wi-Fi profiles | Temporary by default. Use [`--save`](peripherals.md#remember-a-connection-on-a-writable-installation) for opt-in startup from `/etc/omegapi` on this installation. |

**Use trusted media and a controlled serial console.** The writable installation prompts for a local root password on first boot. A fallback to the development image still gives the first UART session a root shell. UUIDs, build IDs and checksums protect against mix-ups and corruption. They do not authenticate the owner of a disk.

## Use the USB image from Actions

1. Follow [the serial boot instructions](boot.md) with the matching kernel and SquashFS. Keep those files on the SD carrier even when using a writable root.
2. Extract `out/debian-usb.ext4.xz` with `xz -dk out/debian-usb.ext4.xz`. This is a 640 MiB **partition image** without a partition table. Restoring it replaces all data on its destination. Use an empty, unmounted first partition of at least 640 MiB on a separate USB disk, with a partition-image restore tool such as GNOME Disks. Confirm the target device and partition before writing. Do not restore it to the SD carrier, a whole disk or SPI flash.
3. Copy the matching `out/debian12-<id>.sqfs.root` selector into `/omegapi-bookworm/` on the SD carrier. Keep its filename unchanged. The USB selector contains the three letters `USB`, a space, the ext4 UUID and a final newline.
4. Attach the USB disk before powering up. Keep other mass-storage devices disconnected so the expected disk enumerates first. Use a powered hub if the drive requires more current than the carrier can supply. Boot using the matching uImage.
5. At the first local setup prompt, choose a root password privately, then log in on ttyS0. The host-side boot monitor finishes before password entry. No default password or SSH server is provided.

Confirm the active root with the following commands.

```sh
cat /run/omega-origin
findmnt -n -o SOURCE,FSTYPE,OPTIONS /
df -h /
```

Expect `Debian ext4 persistent root` and a writable ext4 filesystem. With an overlay root, changes are temporary. Perform an orderly shutdown and wait for the system to halt before removing storage.

## Create a different size or use SD partition 2

The image builder operates only on new regular files. It does not format or mount a device. Start in a checkout with a complete, matching set of current artifacts in `out/`. With Docker, create an image for a 1 GiB USB partition as follows.

```sh
docker build -t omegapi-bookworm:local - < Dockerfile
docker build -t omegapi-linux:local - < Dockerfile.kernel
docker run --rm --network none -v "$PWD:/work" \
  -e DISK_OWNER="$(id -u):$(id -g)" omegapi-linux:local \
  bash scripts/make-disk-root.sh USB 1024
```

The new `build/disk-<id>-USB/` directory contains `debian.ext4`, its selector and checksums. The builder refuses to replace an existing directory. Use the generated pair together. Each new filesystem has a fresh UUID. For a dedicated, already available second SD partition, choose `SD2` in place of `USB` and restore only to that second partition. Leave any existing OpenWrt extroot untouched.

## Selection and recovery

The initramfs validates the SquashFS, reads the optional selector and checks the exact ext4 UUID. Before mounting the selected filesystem read-write, it checks `/etc/omegapi-root` against the build ID on a read-only mount without journal replay. It never writes to the OpenWrt carrier. A missing disk, invalid selector, different UUID or wrong build marker returns to the temporary overlay. This cannot recover from every failure after Debian has started.

To return to the temporary root, shut down cleanly and move the selector out of the SD directory. Removing the USB disk after a clean shutdown also works. With the stock bootloader installed, a normal power-on without the boot-menu button still starts OpenWrt. Back up the writable disk before upgrading to a new build. Do not edit a marker to force an old installation to match a new kernel.
