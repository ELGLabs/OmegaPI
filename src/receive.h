/* SPDX-License-Identifier: GPL-2.0-only */
#include <asm/termbits.h>
#include <asm/ioctls.h>
#include <sys/ioctl.h>
#define BLOCK 6144
static unsigned char raw[BLOCK];
static char line[BLOCK*4/3+32];

static unsigned crc32_data(const unsigned char *p,int len) {
    unsigned c=~0U;
    for(int i=0;i<len;i++) {
        c ^= p[i];
        for(int b=0;b<8;b++) c=(c>>1) ^ (0xedb88320u & -(c&1));
    }
    return ~c;
}
static int hex8(unsigned *value, const char *s) {
    unsigned v=0;
    for(int i=0;i<8;i++) {
        int a=s[i];
        if(a>='0' && a<='9') a-='0';
        else if(a>='a' && a<='f') a=a-'a'+10;
        else return -1;
        v=(v<<4)|a;
    }
    *value=v;
    return 0;
}
static int decode(int n) {
    unsigned buf=0;
    int bits=0,k=0;
    for(int j=0;j<n;j++) {
        int v=line[j+16];
        if(v>='A' && v<='Z') v-='A';
        else if(v>='a' && v<='z') v=v-'a'+26;
        else if(v>='0' && v<='9') v=v-'0'+52;
        else if(v=='+') v=62;
        else if(v=='/') v=63;
        else if(v=='=') break;
        else return -1;
        buf=(buf<<6)|v; bits+=6;
        if(bits>=8) {
            if(k>=BLOCK) return -1;
            bits-=8;
            raw[k++]=(buf>>bits)&255;
        }
    }
    return k;
}
static int getframe(void) {
    int n=0;
    for(;;) {
        int r=read(0,line+n,sizeof(line)-n);
        if(r<=0) return n?0:-1;
        for(int i=0;i<r;i++) if(line[n+i]=='\n') return n+i;
        n+=r;
        if(n==(int)sizeof(line)) return 0;
    }
}
#ifdef SD_COPY_FRAMES
static int base_fd = -1;
static unsigned base_size;

/* A copy record references one block from the read-only base. Both the
 * position and CRC must pass the same checks as an ordinary UART record. */
static int copy_block(int n, unsigned need) {
    unsigned src;
    if (n != 25 || base_fd < 0 || hex8(&src, line + 17) ||
        src > base_size || need > base_size - src)
        return -1;
    if (lseek(base_fd, src, SEEK_SET) != (long)src) return -1;
    return read(base_fd, raw, need);
}
#endif

static int receive(int fd,int size,int pos) {
    for(int bad=0;pos<size && bad<60;) {
        int n = getframe();
        if(n<0) return 2;
        if(n==4 && memcmp(line,"STOP",4)==0) return 3;
        unsigned off=0,crc=0;
        if(n>=20 && !hex8(&off,line) && !hex8(&crc,line+8) && off==(unsigned)pos) {
#ifdef SD_COPY_FRAMES
            int need=size-pos>BLOCK?BLOCK:size-pos;
            int k = line[16] == '@' ? copy_block(n, need) : decode(n-16);
#else
            int k=decode(n-16);
            int need=size-pos>BLOCK?BLOCK:size-pos;
#endif
            if(k==need && crc32_data(raw,k)==crc) {
                if(write(fd,raw,k)!=k) return 4;
                pos+=k;
                if(!(pos%(BLOCK*64)) && fsync(fd)) return 5;
                bad=0;
                printf("OK %d\n",pos);
                continue;
            }
        }
        printf("RETRY %d\n",pos);
        bad++;
    }
    return pos==size && fsync(fd)==0 ? 0:6;
}
