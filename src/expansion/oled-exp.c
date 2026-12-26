// SPDX-License-Identifier: AGPL-3.0-only
// OmegaPI implementation of the Onion OLED API. See README.md for the source
// of the 6-column glyph table and the controller initialization sequence.
#include <oled-exp.h>
#include <ctype.h>
#define BYTES (OLED_EXP_WIDTH * OLED_EXP_PAGES)
static int column, memory;

int _oledSendCommand(int value) {
    return i2c_write(0, OLED_EXP_ADDR, OLED_EXP_REG_COMMAND, value);
}

int _oledSendData(int value) {
    return i2c_write(0, OLED_EXP_ADDR, OLED_EXP_REG_DATA, value);
}

static int commands(const uint8_t *p, int size) {
    for (int i = 0; i < size; ++i)
        if (_oledSendCommand(p[i])) return EXIT_FAILURE;
    return EXIT_SUCCESS;
}
#define SEND(...) commands((uint8_t[]){__VA_ARGS__}, sizeof((uint8_t[]){__VA_ARGS__}))

static int emit(const uint8_t *p, int size) {
    while (size > 0) {
        int count = size > 32 ? 32 : size;
        if (i2c_writeBuffer(0, OLED_EXP_ADDR, OLED_EXP_REG_DATA, (uint8_t *)p, count))
            return EXIT_FAILURE;
        p += count;
        size -= count;
    }
    return EXIT_SUCCESS;
}

int oledSetDisplayPower(int on) { return SEND(on ? 0xaf : 0xae); }
int oledSetDisplayMode(int invert) { return SEND(invert ? 0xa7 : 0xa6); }
int oledSetBrightness(int level) { return level < 0 || level > 255 || SEND(0x81,level); }
int oledSetDim(int dim) { return oledSetBrightness(dim ? 0 : 0xcf); }
int oledSetMemoryMode(int mode) {
    if (mode < 0 || mode > 2 || SEND(0x20,mode)) return EXIT_FAILURE;
    memory = mode;
    return EXIT_SUCCESS;
}

int oledSetColumnAddressing(int start, int end) {
    return start < 0 || start > end || end >= 128 || SEND(0x21,start,end);
}

int oledSetTextColumns(void) { return oledSetColumnAddressing(0,125); }
int oledSetImageColumns(void) { return oledSetColumnAddressing(0,127); }

int oledSetCursorByPixel(int row, int pixel) {
    if (row < 0 || row >= 8 || pixel < 0 || pixel >= 128) return EXIT_FAILURE;
    column = pixel;
    if (memory == OLED_EXP_MEM_PAGE_ADDR_MODE)
        return SEND(0xb0 | row, pixel & 15, 0x10 | (pixel >> 4));
    return SEND(0x21,pixel,127,0x22,row,7);
}

int oledSetCursor(int row, int col) {
    return col < 0 || col >= 21 || oledSetCursorByPixel(row, 6 * col);
}

int oledDraw(uint8_t *buffer, int size) {
    return !buffer || size <= 0 || size > BYTES || oledSetMemoryMode(0)
        || oledSetCursor(0, 0) || emit(buffer, size);
}

int oledClear(void) {
    uint8_t empty[BYTES] = {0};
    return oledDraw(empty, BYTES);
}

int oledCheckInit(void) {
    return _oledSendCommand(0xe3); // SSD1306 NOP. The serial interface is write only.
}

int oledDriverInit(void) {
    if (oledSetDisplayPower(0)) return EXIT_FAILURE;
    usleep(4500);
    if (SEND(0xd5,0x80,0xa8,0x3f,0xd3,0,0x40,0x8d,0x14,0x20,0,0xa0,0xc0,
             0xda,0x12,0x81,0xcf,0xd9,0xf1,0xdb,0x40,0xa4,0xa6,0x2e))
        return EXIT_FAILURE;
    return oledClear() || oledSetDisplayPower(1);
}

int oledWriteByte(int byte) {
    if (byte < 0 || byte > 255 || _oledSendData(byte)) return EXIT_FAILURE;
    column = (column + 1) % 128;
    return EXIT_SUCCESS;
}

int oledWriteChar(char c) {
    if (c < 32 || (unsigned char)c > 126) return EXIT_FAILURE;
    if (column > 122)
        while (column) if (oledWriteByte(0)) return EXIT_FAILURE;
    if (emit(asciiTable[c - 32], 6)) return EXIT_FAILURE;
    column = (column + 6) % 128;
    return EXIT_SUCCESS;
}

int oledWrite(char *msg) {
    if (!msg) return EXIT_FAILURE;
    for (; *msg; ++msg) {
        if (*msg == '\n' || (*msg == '\\' && msg[1] == 'n')) {
            if (*msg == '\\') ++msg;
            do { if (oledWriteByte(0)) return EXIT_FAILURE; } while (column);
        } else if (oledWriteChar(*msg)) return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

int oledScrollStop(void) { return SEND(0x2e); }
static int invalidScroll(int direction, int speed, int start, int stop) {
    return direction < 0 || direction > 1 || speed < 0 || speed > 7 ||
           start < 0 || stop > 7 || start > stop;
}
int oledScroll(int direction, int speed, int start, int stop) {
    return invalidScroll(direction,speed,start,stop)
        || SEND(0x2e,direction ? 0x26 : 0x27,0,start,speed,stop,0,255,0x2f);
}
int oledScrollDiagonal(int direction, int speed, int fixed, int rows, int offset, int start, int stop) {
    return invalidScroll(direction,speed,start,stop) || fixed < 0 || fixed > 63 ||
        rows < 1 || rows > 64 - fixed || offset < 1 || offset > 63 ||
        SEND(0x2e,0xa3,fixed,rows,direction ? 0x29 : 0x2a,0,start,speed,stop,offset,0x2f);
}

// Onion .lcd files hold one 128 by 64 framebuffer as hex pairs.
int oledReadLcdFile(char *file, uint8_t *buffer) {
    if (!file || !buffer) return EXIT_FAILURE;
    FILE *fp = fopen(file, "r");
    if (!fp) return EXIT_FAILURE;
    size_t i = 0;
    int c;
    char digits[2 * BYTES + 1];
    while ((c = fgetc(fp)) != EOF) {
        if (isspace(c)) continue;
        if (!isxdigit(c) || i == sizeof digits - 1) break;
        digits[i++] = c;
    }
    int ok = c == EOF && !ferror(fp) && i == sizeof digits - 1;
    fclose(fp);
    digits[i] = 0;
    return !ok || oledReadLcdData(digits, buffer);
}

int oledReadLcdData(char *data, uint8_t *buffer) {
    if (!data || !buffer || strlen(data) != 2 * BYTES) return EXIT_FAILURE;
    for (int i = 0; i < BYTES; ++i) {
        char pair[3] = {data[2*i], data[2*i+1], 0};
        if (!isxdigit((unsigned char)pair[0]) || !isxdigit((unsigned char)pair[1]))
            return EXIT_FAILURE;
        buffer[i] = strtol(pair, NULL, 16);
    }
    return EXIT_SUCCESS;
}
