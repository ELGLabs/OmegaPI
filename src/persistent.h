/* SPDX-License-Identifier: GPL-2.0-only
 * A trusted boot card can explicitly select a separate writable ext4 root.
 * Only a fixed secondary device, the exact UUID and a matching build marker
 * qualify. Never mount the carrier read-write or replay an unrelated journal.
 */
#ifndef USB_ROOT
#define USB_ROOT "/dev/sda1"
#endif
#ifndef SD_ROOT
#define SD_ROOT "/dev/mmcblk0p2"
#endif
#define SELECTOR IMAGE ".root"
#define ROOT_MARK "/newroot/etc/omegapi-root"
#define DISK_MAGIC "OmegaPI-Root-v1 " PAYLOAD_FILE "\n"

static int read_exact_file(const char *path, char *dst, unsigned int size)
{
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0)
        return -1;
    char end;
    int ok = read(fd, dst, size) == (int)size && read(fd, &end, 1) == 0;
    close(fd);
    return ok ? 0 : -1;
}

/* ext4 s_magic and s_uuid are at offsets 0x38 and 0x68 in the superblock. */
static int matching_disk(const char *dev, const char *uuid)
{
    unsigned char sb[128];
    int fd = open(dev, O_RDONLY | O_NOFOLLOW);
    if (fd < 0)
        return -1;
    int ok = lseek(fd, 1024, SEEK_SET) == 1024 &&
             read(fd, sb, sizeof(sb)) == sizeof(sb);
    close(fd);
    if (!ok || sb[56] != 0x53 || sb[57] != 0xef)
        return 0;
    const char *hex = "0123456789abcdef";
    int nonzero = 0;
    for (int i = 0; i < 16; i++) {
        if (i == 4 || i == 6 || i == 8 || i == 10)
            if (*uuid++ != '-')
                return 0;
        int b = sb[104 + i];
        nonzero |= b;
        if (*uuid++ != hex[b >> 4] || *uuid++ != hex[b & 15])
            return 0;
    }
    return nonzero != 0;
}

static int root_is_ready(void)
{
    char flag[sizeof(DISK_MAGIC) - 1];
    if (read_exact_file(ROOT_MARK, flag, sizeof(flag)) ||
        memcmp(flag, DISK_MAGIC, sizeof(flag)))
        return 0;
    int fd = open("/newroot/sbin/init", O_RDONLY);
    if (fd < 0)
        return 0;
    close(fd);
    return 1;
}

static const char *persistent_root(void)
{
    char sel[41]; /* "USB " or "SD2 ", canonical lower-case UUID, LF */
    if (read_exact_file(SELECTOR, sel, sizeof(sel)) || sel[40] != '\n')
        return NULL;
    const char *dev = NULL;
    if (!memcmp(sel, "USB ", 4))
        dev = USB_ROOT;
    if (!memcmp(sel, "SD2 ", 4))
        dev = SD_ROOT;
    if (!dev || !strcmp(dev, CARRIER))
        return NULL;
    int found = -1;
    for (int i = 0; i < 80 && found < 0; i++) {
        found = matching_disk(dev, sel + 4);
        if (found < 0)
            delay_ms(100);
    }
    if (found != 1) {
        puts("OMEGAPI-DISK No matching ext4 UUID. Staying in RAM.");
        return NULL;
    }
    if (mount(dev, "/newroot", "ext4", MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC, "noload")) {
        printf("OMEGAPI-DISK Cannot check %s (errno %d). Staying in RAM.\n", dev, errno);
        return NULL;
    }
    int ok = root_is_ready();
    must(umount2("/newroot", 0), "detach disk check");
    if (!ok || matching_disk(dev, sel + 4) != 1) {
        puts("OMEGAPI-DISK Unmatched root marker. Staying in RAM.");
        return NULL;
    }
    if (mount(dev, "/newroot", "ext4", MS_NOATIME, "errors=remount-ro")) {
        printf("OMEGAPI-DISK Cannot mount %s (errno %d). Staying in RAM.\n", dev, errno);
        return NULL;
    }
    if (!root_is_ready()) {
        must(umount2("/newroot", 0), "detach disk after journal replay");
        puts("OMEGAPI-DISK Root changed after journal replay. Staying in RAM.");
        return NULL;
    }
    printf("OMEGAPI-DISK Writable Debian root on %s\n", dev);
    return dev;
}
