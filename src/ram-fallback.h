/* SPDX-License-Identifier: GPL-2.0-only
 * Receive the same previously packaged root filesystem in tmpfs when the
 * SD controller is unavailable. The client confirms the file size and CRC.
 */
#include "receive.h"
static void diagnose(const char *path)
{
    char b[1400];
    int f=open(path,O_RDONLY);
    if(f<0){printf("OMEGAPI-PROBE %s unavailable, errno %d\n",path,errno);return;}
    int n=read(f,b,sizeof(b)-1);
    if(n>=0){ b[n]=0;printf("OMEGAPI-PROBE %s\n%s\n",path,b); }
    close(f);
}
static void quiet(int level)
{
    char val='0'+level;
    int f=open("/proc/sys/kernel/printk",O_WRONLY);
    if(f>=0){ int ignored=write(f,&val,1); (void)ignored; close(f); }
}
static int ram_image(void) {
    struct termios old,t;
    int tty=open("/dev/ttyS0",O_RDWR|O_NOCTTY);
    must(tty,"UART0");
    must(ioctl(tty,TCGETS,&old),"read console settings");
    must(mount("tmpfs","/rx","tmpfs",MS_NOSUID|MS_NODEV|MS_NOEXEC,"mode=0700,size=65m"),"RAM carrier");
    int fd=open("/rx/root.sqfs",O_RDWR|O_CREAT|O_EXCL,0600);
    must(fd,"create ramdisk");
    // Switch stdin and stdout to the physical tty for the duration of the transfer.
    int ci=dup(0),co=dup(1);
    must(ci,"save stdin");must(co,"save stdout");
    must(dup2(tty,0),"UART stdin");must(dup2(tty,1),"UART stdout");
    t=old;t.c_lflag=0;t.c_iflag=0;t.c_oflag=0;
    t.c_cflag=(old.c_cflag & ~(CBAUD|CSIZE|PARENB|CSTOPB|CRTSCTS))|CLOCAL|CREAD|CS8|B500000;
    t.c_cc[VMIN]=0;t.c_cc[VTIME]=240;
    quiet(1);
    int rc=1;
    for(int tries=0;tries<5 && rc;tries++) {
        int pos=lseek(fd,0,SEEK_END);
        must(pos,"RAM position");
        if(pos==PAYLOAD_SIZE){rc=0;break;}
        printf("\nOMEGAPI-UART-RX %d %u 500000\n",pos,PAYLOAD_SIZE);
        delay_ms(200);
        must(ioctl(tty,TCSETSW,&t),"set speed");
        rc=receive(fd,PAYLOAD_SIZE,pos);
        delay_ms(400);
        must(ioctl(tty,TCSETSW,&old),"restore speed");
        delay_ms(500);
    }
    must(dup2(ci,0),"restore stdin");must(dup2(co,1),"restore stdout");
    close(ci);close(co);close(tty);
    quiet(7);
    if(rc) die("no root image over UART");
    close(fd);
    return open("/rx/root.sqfs",O_RDONLY);
}
