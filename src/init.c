/* SPDX-License-Identifier: GPL-2.0-only
 * Built into the test kernel's initramfs. The SD card is only a carrier.
 * Writes use a tmpfs overlay unless a paired, separate disk is selected.
 */
#include <sys/mount.h>
#include <sys/ioctl.h>
#include <sys/reboot.h>
#include <linux/loop.h>
#include "payload.h"
#ifndef CARRIER
#define CARRIER "/dev/mmcblk0p1"
#endif
#define IMAGE "/sd/omegapi-bookworm/" PAYLOAD_FILE
static unsigned char buf[32768];
static unsigned table[256];

/* Keep this 32-bit MIPS delay on the four-register syscall path.
 * A six-argument pselect from nolibc can refer to the wrong stack slot
 * when GCC uses $sp itself as the timeout pointer. */
static void delay_ms(unsigned ms)
{
    struct __kernel_timespec t = { ms / 1000, (ms % 1000) * 1000000ULL };
    long rc;
    do {
        rc = __nolibc_syscall4(__NR_clock_nanosleep_time64, 1, 0, &t, &t);
    } while (rc == -EINTR);
}
static void die(const char *why)
{
    int e=errno;
    printf("\nOMEGAPI-ERROR %s (errno %d). Requesting restart in 20 seconds.\n",why,e);
    delay_ms(20000);
    puts("OMEGAPI-RESTART requested");
    int rc=reboot(LINUX_REBOOT_CMD_RESTART);
    printf("OMEGAPI-RESTART returned %d errno %d\n",rc,errno);
    for (;;) delay_ms(3600000);
}
static void must(int ret, const char *step) { if (ret < 0) die(step); }

#include "ram-fallback.h"
#include "persistent.h"
static int verify(int fd)
{
    unsigned crc=~0u, count=0;
    for (unsigned i=0; i<256; i++) {
        unsigned v=i;
        for (unsigned j=0;j<8;j++) v=(v>>1)^(0xedb88320u & -(v&1));
        table[i]=v;
    }
    for (;;) {
        int n=read(fd,buf,sizeof(buf));
        if(n<0) return -1;
        if (n==0) break;
        count+=n;
        if (count > PAYLOAD_SIZE) return -1;
        for(int i=0;i<n;i++) crc=table[(crc^buf[i])&255]^(crc>>8);
    }
    if(count!=PAYLOAD_SIZE || ~crc!=PAYLOAD_CRC) return -1;
    must(lseek(fd,0,SEEK_SET),"rewind");
    puts("OMEGAPI-IMAGE CRC and length OK");
    return 0;
}
static void putfile(const char *path, const char *data)
{
    int fd=open(path,O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW,0600);
    must(fd,path);
    if(write(fd,data,strlen(data))!=(int)strlen(data)) die("status write");
    close(fd);
}
int main(int argc,char **argv,char **envp)
{
    if (getpid()!=1) return 2;
    puts("\nOMEGAPI-INIT Waiting for " CARRIER);
    must(mount("devtmpfs","/dev","devtmpfs",MS_NOSUID,"mode=0755"),"devtmpfs");
    must(mount("proc","/proc","proc",MS_NOSUID|MS_NODEV|MS_NOEXEC,0),"proc");
    must(mount("sysfs","/sys","sysfs",MS_NOSUID|MS_NODEV|MS_NOEXEC,0),"sysfs");
    int fd=-1, uart=0;
    for (int t=0; t<140 && fd<0;t++) {
        fd=open(CARRIER,O_RDONLY);
        if(fd<0) delay_ms(100);
    }
    if(fd>=0) {
        close(fd);
        fd=-1;
        // Prevent replay of the OpenWrt extroot journal, even on unclean shutdown.
        if (mount(CARRIER,"/sd","ext4",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC,"noload")==0)
            fd=open(IMAGE,O_RDONLY|O_NOFOLLOW);
        if (fd>=0 && verify(fd)<0) {close(fd);fd=-1;}
    }
    if(fd<0) {
        puts("OMEGAPI-FALLBACK No readable SD image. Using the RAM carrier.");
        diagnose("/proc/partitions");
        diagnose("/proc/interrupts");
        diagnose("/sys/bus/platform/devices/10130000.mmc/uevent");
        diagnose("/sys/class/mmc_host/mmc0/uevent");
        uart=1;
        fd=ram_image();
        must(fd,"reopen RAM image");
        must(verify(fd),"bad RAM root image");
    }
    const char *disk = uart ? NULL : persistent_root();
    if (disk) {
        close(fd);
        must(umount2("/sd", 0), "detach SD carrier");
    } else {
        puts("OMEGAPI-ROOT RAM session. Changes will be lost at power off.");
        int loop=open("/dev/loop0",O_RDONLY);
        must(loop,"open loop");
        must(ioctl(loop,LOOP_SET_FD,fd),"assign loop");
        close(fd);
        must(mount("/dev/loop0","/base","squashfs",MS_RDONLY,0),"mount Debian");
        close(loop);
        must(mount("tmpfs","/ram","tmpfs",MS_NOSUID|MS_NODEV,uart ? "mode=0700,size=16m" : "mode=0700,size=40m"),"ram");
        must(mkdir("/ram/upper",0755),"upper");
        must(mkdir("/ram/work",0700),"work");
        must(mount("overlay","/newroot","overlay",MS_NOATIME,
            "lowerdir=/base,upperdir=/ram/upper,workdir=/ram/work"),"mount overlay");
    }
    must(mount("tmpfs","/newroot/run","tmpfs",MS_NOSUID|MS_NODEV,"mode=0755,size=10m"),"run");
    if (!disk)
        putfile("/newroot/run/omegapi-once","serial trial\n");
    if (disk)
        putfile("/newroot/run/omega-origin",
                "Carrier " CARRIER " ext4 ro,noload (detached)\nDebian ext4 persistent root\n");
    else
        putfile("/newroot/run/omega-origin",uart?"Carrier UART tmpfs, squashfs /dev/loop0 lower, tmpfs upper\n":"Carrier " CARRIER " ext4 ro,noload\nDebian squashfs /dev/loop0 lower, tmpfs upper\n");
    must(mount("/dev","/newroot/dev",0,MS_MOVE,0),"move dev");
    must(mount("/sys","/newroot/sys",0,MS_MOVE,0),"move sys");
    must(mount("/proc","/newroot/proc",0,MS_MOVE,0),"move proc");
    must(chdir("/newroot"),"newroot");
    // Newer upstream kernels support pivot_root from initramfs.
    if (__nolibc_syscall2(__NR_pivot_root,".",".")==0) {
        must(umount2(".",2),"detach old root");
        must(chdir("/"),"cd /");
        puts("OMEGAPI-ROOT pivot_root completed");
    } else {
        // Classic switch_root for pre-nullfs kernels (e.g. the QEMU test).
        must(mount(".","/",0,MS_MOVE,0),"switch root mount");
        must(chroot("."),"set root");
        must(chdir("/"),"cd /");
        puts("OMEGAPI-ROOT switch_root completed");
    }
    char *args[]={"/sbin/init",NULL};
    char *env[]={"PATH=/usr/local/sbin:/usr/local/bin:/sbin:/usr/sbin:/bin:/usr/bin","HOME=/","TERM=vt100",NULL};
    puts("OMEGAPI-EXEC Debian /sbin/init PID 1");
    execve(args[0],args,env);
    die("exec /sbin/init");
    return 1;
}
