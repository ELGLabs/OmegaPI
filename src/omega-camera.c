// SPDX-License-Identifier: GPL-2.0-only
// One MJPEG frame from the first USB camera. No HTTP listener or persistent recording.
#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define MAX_BYTES (1024u*1024u)
struct mapped { uint8_t *p; size_t size; };

static int call(int fd, unsigned long op, void *arg) {
    int result;
    do { result=ioctl(fd,op,arg); } while(result < 0 && errno==EINTR);
    return result;
}

static int capture(int fd) {
    struct v4l2_capability caps = {0};
    if (call(fd, VIDIOC_QUERYCAP, &caps) < 0) return 1;
    uint32_t flags=(caps.capabilities & V4L2_CAP_DEVICE_CAPS) ? caps.device_caps : caps.capabilities;
    if (!(flags&V4L2_CAP_VIDEO_CAPTURE) || !(flags&V4L2_CAP_STREAMING)) return 1;
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    struct v4l2_format fmt = {.type=type};
    fmt.fmt.pix.width=640;
    fmt.fmt.pix.height=480;
    fmt.fmt.pix.field=V4L2_FIELD_ANY;
    fmt.fmt.pix.pixelformat=V4L2_PIX_FMT_MJPEG;
    if (call(fd,VIDIOC_S_FMT,&fmt)<0 || fmt.fmt.pix.pixelformat!=V4L2_PIX_FMT_MJPEG ||
        fmt.fmt.pix.sizeimage > 2*MAX_BYTES) return 1;
    struct mapped map[3] = {0};
    struct v4l2_requestbuffers req = {.count=3,.type=type,.memory=V4L2_MEMORY_MMAP};
    if (call(fd,VIDIOC_REQBUFS,&req)<0 || !req.count || req.count>3) return 1;
    for (unsigned i=0; i<req.count; ++i) {
        struct v4l2_buffer b={.type=type,.index=i,.memory=V4L2_MEMORY_MMAP};
        if (call(fd,VIDIOC_QUERYBUF,&b)<0 || !b.length || b.length>2*MAX_BYTES) return 1;
        map[i].size=b.length;
        map[i].p=mmap(NULL,b.length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,b.m.offset);
        if(map[i].p==MAP_FAILED || call(fd,VIDIOC_QBUF,&b)<0) return 1;
    }
    if (call(fd,VIDIOC_STREAMON,&type)<0) return 1;
    int result=1;
    for (int attempt=0;attempt<3;++attempt) {
        struct pollfd wait={.fd=fd,.events=POLLIN};
        if (poll(&wait,1,2000)<=0) break;
        struct v4l2_buffer b={.type=type,.memory=V4L2_MEMORY_MMAP};
        if(call(fd,VIDIOC_DQBUF,&b)<0 || b.index>=req.count) break;
        unsigned n=b.bytesused;
        uint8_t *data=map[b.index].p;
        if(!(b.flags&V4L2_BUF_FLAG_ERROR) && n>=4 && n<=MAX_BYTES && n<=map[b.index].size
            && data[0]==0xff && data[1]==0xd8) {
            while(n>4 && data[n-1]==0) --n;
            if(data[n-2]==0xff && data[n-1]==0xd9) {
                result=fwrite(data,1,n,stdout)!=n || fflush(stdout);
                break;
            }
        }
        if(call(fd,VIDIOC_QBUF,&b)<0) break;
    }
    call(fd,VIDIOC_STREAMOFF,&type);
    for(unsigned i=0;i<req.count;++i) munmap(map[i].p,map[i].size);
    return result;
}

int main(int argc, char **argv) {
    if(argc==2 && !strcmp(argv[1],"--help")) {
        puts("omega-camera > frame.jpg    Capture one MJPEG frame from /dev/video0.");
        return 0;
    }
    if(argc!=1 || isatty(STDOUT_FILENO)) return 2;
    int fd=open("/dev/video0",O_RDWR|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0 || flock(fd,LOCK_EX|LOCK_NB)<0) return 1;
    int rc=capture(fd);
    close(fd);
    return rc;
}
