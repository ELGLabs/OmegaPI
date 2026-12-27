// SPDX-License-Identifier: AGPL-3.0-only
// Linux i2c-dev transport for Onion's expansion API. No access on library load.
#include <onion-i2c.h>
#include <limits.h>

int _i2c_getFd(int adapter, int *fd) {
    if (!fd || adapter < 0 || adapter > 255) return EXIT_FAILURE;
    char path[32];
    snprintf(path, sizeof path, I2C_DEV_PATH, adapter);
    *fd = open(path, O_RDWR | O_CLOEXEC);
    if (*fd < 0) return EXIT_FAILURE;
    if (adapter == 0) {
        /* Check with the adapter open so omega mux can see this consumer. */
        const char *mux = "/sys/bus/platform/devices/omega-mux-i2c/mode";
        int m = open(mux, O_RDONLY | O_CLOEXEC);
        char mode[8];
        int busy = m < 0 ? errno != ENOENT :
            (read(m, mode, sizeof mode) != 4 || memcmp(mode, "i2c\n", 4));
        if (m >= 0) close(m);
        if (busy) {
            close(*fd);
            *fd = -1;
            errno = EBUSY;
            return EXIT_FAILURE;
        }
    }
    return EXIT_SUCCESS;
}

int _i2c_releaseFd(int fd) {
    return fd < 0 || close(fd) < 0;
}

int _i2c_setDevice(int fd, int addr) {
    return addr < 8 || addr > 0x77 || ioctl(fd, I2C_TENBIT, 0) < 0 ||
           ioctl(fd, I2C_SLAVE, addr) < 0;
}

int _i2c_setDevice10bit(int fd, int addr) {
    return addr < 0 || addr > 0x3ff || ioctl(fd, I2C_TENBIT, 1) < 0 ||
           ioctl(fd, I2C_SLAVE, addr) < 0;
}

/* For a register read, keep the address write and repeated start together. */
static int transfer(int bus, int dev, uint8_t *out, int n, uint8_t *in, int m) {
    if (n < 0 || m < 0 || n > 8192 || m > 8192 || (!n && !m) ||
        (n && !out) || (m && !in)) return EXIT_FAILURE;
    int fd;
    if (_i2c_getFd(bus, &fd)) return EXIT_FAILURE;
    struct i2c_msg msgs[2];
    int count = 0;
    if (n) msgs[count++] = (struct i2c_msg){dev, 0, n, out};
    if (m) msgs[count++] = (struct i2c_msg){dev, I2C_M_RD, m, in};
    struct i2c_rdwr_ioctl_data req = {msgs, count};
    int failed = _i2c_setDevice(fd, dev) || ioctl(fd, I2C_RDWR, &req) != count;
    int closed = _i2c_releaseFd(fd);
    return failed || closed;
}

int i2c_writeMultiByteAddr(int bus, int dev, uint8_t *prefix, int n, uint8_t *data, int size) {
    if (!prefix || n < 1 || n > 8192 || size < 0 || size > 8192 - n ||
        (size && !data)) return EXIT_FAILURE;
    uint8_t *bytes = malloc(n + size);
    if (!bytes) return EXIT_FAILURE;
    memcpy(bytes, prefix, n);
    if (size) memcpy(bytes + n, data, size);
    int result = transfer(bus, dev, bytes, n + size, NULL, 0);
    free(bytes);
    return result;
}

int i2c_writeBuffer(int bus, int dev, int reg, uint8_t *data, int size) {
    uint8_t prefix = reg;
    return reg < 0 || reg > 255 || i2c_writeMultiByteAddr(bus, dev, &prefix, 1, data, size);
}

int i2c_writeBufferRaw(int bus, int dev, uint8_t *data, int size) {
    return transfer(bus, dev, data, size, NULL, 0);
}

int _i2c_writeBuffer(int bus, int dev, uint8_t *data, int size) {
    return i2c_writeBufferRaw(bus, dev, data, size);
}

int i2c_writeBytes(int bus, int dev, int reg, int value, int n) {
    uint8_t bytes[sizeof value];
    if (n < 1 || n > (int)sizeof value) return EXIT_FAILURE;
    for (int i = 0; i < n; i++) bytes[i] = (unsigned)value >> (i * CHAR_BIT);
    return i2c_writeBuffer(bus, dev, reg, bytes, n);
}

int i2c_write(int bus, int dev, int reg, int value) {
    return i2c_writeBytes(bus, dev, reg, value, 1);
}

int i2c_readMultiByteAddr(int bus, int dev, uint8_t *prefix, int n, uint8_t *data, int size) {
    return n < 1 || size < 1 || transfer(bus, dev, prefix, n, data, size);
}

int i2c_read(int bus, int dev, int reg, uint8_t *data, int size) {
    uint8_t prefix = reg;
    return reg < 0 || reg > 255 || i2c_readMultiByteAddr(bus, dev, &prefix, 1, data, size);
}

int i2c_readRaw(int bus, int dev, uint8_t *data, int size) {
    return transfer(bus, dev, NULL, 0, data, size);
}

int i2c_readByte(int bus, int dev, int reg, int *value) {
    uint8_t result;
    if (!value || i2c_read(bus, dev, reg, &result, 1)) return EXIT_FAILURE;
    *value = result;
    return EXIT_SUCCESS;
}
