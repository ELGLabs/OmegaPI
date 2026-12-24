/* SPDX-License-Identifier: GPL-2.0-only
 * Standalone RAM-only KSEG1 application for Onion Omega2+ / Omega2S+ U-Boot.
 * Receives a single, bounded kernel image in RAM over UART0. No flash operations.
 * The loader returns to the monitor. The host validates with U-Boot's crc32
 * before asking bootm to process the legacy kernel image.
 */
#ifndef IMAGE_SIZE
#error Supply IMAGE_SIZE in bytes
#endif
#if IMAGE_SIZE < 64 || IMAGE_SIZE >= 0x1000000
#error Refusing unexpected size
#endif
#define CHUNK 3072
typedef unsigned int u32;
typedef unsigned char u8;
#define UART ((volatile u32 *)0xb0000c00u)
#define KERNEL ((volatile u8 *)0x82000000u)
static inline u32 ticks(void) {
    u32 v;
    __asm__ volatile ("mfc0 %0,$9" : "=r"(v));
    return v;
}
static void tx(u32 c) {
    while (!(UART[5]&0x40)) {}
    UART[0]=c;
}
static int rx(void) {
    u32 start=ticks();
    while (!(UART[5]&1)) {
        if(ticks()-start>2400000000u) return -1;
    }
    return UART[0]&255;
}
static void hex(u32 n) {
    for(int i=28;i>=0;i-=4){
        unsigned d=(n>>i)&15;
        tx(d<10?48+d:87+d);
    }
}
static int b64(int c) {
    if (c>='A' && c<='Z') return c-'A';
    if (c>='a' && c<='z') return c-'a'+26;
    if (c>='0' && c<='9') return c-'0'+52;
    if (c=='+') return 62;
    if (c=='/') return 63;
    return -1;
}
__attribute__((section(".text.entry")))
int entry(int argc,char **argv) {
    u32 pos=0;
    tx('~');tx('R');hex(IMAGE_SIZE);tx('\n');
    while(pos<IMAGE_SIZE) {
        int cmd=rx();
        if(cmd<0 || cmd=='!') return 1;
        if(cmd!='@') continue;
        u32 bits=0,buf=0,crc=~0u,n=0;
        u32 need=IMAGE_SIZE-pos;
        if(need>CHUNK)need=CHUNK;
        int ok=1;
        for(;;) {
            int c=rx();
            if(c<0 || c=='!') return 2;
            if(c=='.')break;
            int v=b64(c);
            if(v<0) {ok=0;continue;}
            buf=(buf<<6)|(u32)v;
            bits+=6;
            if(bits<8)continue;
            bits-=8;
            if(n>=need){ok=0;continue;}
            u8 b=(buf>>bits)&255;
            KERNEL[pos+n++]=b;
            crc^=b;
            for(int i=0;i<8;i++)crc=(crc>>1)^(0xedb88320u & -(crc&1));
        }
        tx('~');tx(ok && n==need?'C':'E');hex(~crc);tx('\n');
        cmd=rx();
        if(cmd<0 || cmd=='!')return 3;
        if(cmd=='Y' && ok && n==need)pos+=n;
        tx('~');tx('P');hex(pos);tx('\n');
    }
    __asm__ volatile ("sync" : : : "memory");
    return 0;
}
