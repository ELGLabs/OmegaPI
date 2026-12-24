/* SPDX-License-Identifier: GPL-2.0-only
 * Receive a single bounded file on the local console. Uses the MIPS O32 Linux ABI.
 * No device writes. Both filenames are exclusive to the trial directory.
 */
#include "receive.h"
int main(int argc,char **argv,char **envp) {
    struct termios old,t;
    if(argc!=4) return 1;
    int size=atoi(argv[1]),speed=atoi(argv[2]),pos=atoi(argv[3]);
    if(size<=0 || size>70000000 || pos<0 || pos>=size || pos%BLOCK) return 1;
    if(speed!=115200 && speed!=500000) return 1;
    if(ioctl(0,TCGETS,&old)<0) {puts("NO TTY");return 1;}
    int fd=open("payload.part",O_WRONLY|O_CREAT|O_NOFOLLOW|(pos?0:O_EXCL),0600);
    if(fd<0 || lseek(fd,0,SEEK_END)!=pos) {puts("BAD FILE");return 1;}
    t=old;
    t.c_lflag=0;t.c_iflag=0;t.c_oflag=0;
    t.c_cflag=(old.c_cflag & ~(CBAUD | CSIZE | PARENB | CSTOPB | CRTSCTS)) | CLOCAL | CREAD | CS8 |
        (speed==500000?B500000:B115200);
    t.c_cc[VMIN]=0;t.c_cc[VTIME]=200;
    printf("OMEGA-RX %d %d\n",pos,speed);
    if(ioctl(0,TCSETSW,&t)<0) { puts("SPEED ERROR"); return 1; }
    int rc=receive(fd,size,pos);
    close(fd);
    ioctl(0,TCSETSW,&old);
    printf("\nOMEGA-END %d\n",rc);
    return rc;
}
