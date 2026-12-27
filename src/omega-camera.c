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
#include <sys/stat.h>
#include <unistd.h>

#define MAX_BYTES (1024u*1024u)
#define CAMERA_CONFIG "/etc/omegapi/camera"
struct mapped { uint8_t *p; size_t size; };
struct mode { unsigned width, height, fps; };

static int resolution(const char *value, struct mode *mode) {
    static const struct { const char *name; unsigned w, h; } sizes[] = {
        {"320x240",320,240}, {"640x480",640,480},
        {"800x600",800,600}, {"1280x720",1280,720}
    };
    for (size_t i=0; i<sizeof(sizes)/sizeof(*sizes); i++) {
        if (strcmp(value, sizes[i].name)) continue;
        mode->width=sizes[i].w;
        mode->height=sizes[i].h;
        return 0;
    }
    return -1;
}

static int preferences(const char *path, struct mode *mode) {
    int fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    if (fd<0) return errno==ENOENT ? 0 : -1;
    struct stat st;
    char data[24];
    int ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size>0 &&
        st.st_size<(off_t)sizeof(data) && read(fd,data,st.st_size)==st.st_size;
    close(fd);
    if (!ok || data[st.st_size-1]!='\n' || memchr(data,0,st.st_size)) return -1;
    data[st.st_size-1]=0;
    char *fps=strchr(data,' ');
    if (!fps) return -1;
    *fps++=0;
    if (!*fps || strlen(fps)>2 || strspn(fps,"0123456789")!=strlen(fps)) return -1;
    unsigned n=0;
    for (;*fps;++fps) n=10*n+(*fps-'0');
    if (n>30 || resolution(data,mode)) return -1;
    mode->fps=n;
    return 0;
}

static int call(int fd, unsigned long op, void *arg) {
    int result;
    do { result=ioctl(fd,op,arg); } while(result < 0 && errno==EINTR);
    return result;
}

static int capture(int fd, const struct mode *mode) {
    struct v4l2_capability caps = {0};
    if (call(fd, VIDIOC_QUERYCAP, &caps) < 0) return 1;
    uint32_t flags=(caps.capabilities & V4L2_CAP_DEVICE_CAPS) ? caps.device_caps : caps.capabilities;
    if (!(flags&V4L2_CAP_VIDEO_CAPTURE) || !(flags&V4L2_CAP_STREAMING)) return 1;
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    struct v4l2_format fmt = {.type=type};
    fmt.fmt.pix.width=mode->width;
    fmt.fmt.pix.height=mode->height;
    fmt.fmt.pix.field=V4L2_FIELD_ANY;
    fmt.fmt.pix.pixelformat=V4L2_PIX_FMT_MJPEG;
    if (call(fd,VIDIOC_S_FMT,&fmt)<0 || fmt.fmt.pix.pixelformat!=V4L2_PIX_FMT_MJPEG ||
        !fmt.fmt.pix.width || !fmt.fmt.pix.height ||
        fmt.fmt.pix.width>1280 || fmt.fmt.pix.height>720 ||
        fmt.fmt.pix.sizeimage > 2*MAX_BYTES) return 1;
    if (mode->fps) {
        struct v4l2_streamparm parm={.type=type};
        if (call(fd,VIDIOC_G_PARM,&parm)==0 &&
            (parm.parm.capture.capability & V4L2_CAP_TIMEPERFRAME)) {
            parm.parm.capture.timeperframe.numerator=1;
            parm.parm.capture.timeperframe.denominator=mode->fps;
            if (call(fd,VIDIOC_S_PARM,&parm)<0)
                fputs("Camera kept its default frame rate.\n",stderr);
        }
    }
    struct mapped map[3] = {0};
    struct v4l2_requestbuffers req = {.count=3,.type=type,.memory=V4L2_MEMORY_MMAP};
    if (call(fd,VIDIOC_REQBUFS,&req)<0 || !req.count || req.count>3) return 1;
    int result=1;
    unsigned mapped=0;
    for (unsigned i=0; i<req.count; ++i) {
        struct v4l2_buffer b={.type=type,.index=i,.memory=V4L2_MEMORY_MMAP};
        if (call(fd,VIDIOC_QUERYBUF,&b)<0 || !b.length || b.length>2*MAX_BYTES) goto done;
        map[i].size=b.length;
        map[i].p=mmap(NULL,b.length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,b.m.offset);
        if(map[i].p==MAP_FAILED) goto done;
        mapped++;
        if(call(fd,VIDIOC_QBUF,&b)<0) goto done;
    }
    if (call(fd,VIDIOC_STREAMON,&type)<0) goto done;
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
done:
    for(unsigned i=0;i<mapped;++i) munmap(map[i].p,map[i].size);
    return result;
}

int main(int argc, char **argv) {
    if(argc==2 && !strcmp(argv[1],"--help")) {
        puts("omega-camera [--resolution WIDTHxHEIGHT] > frame.jpg\n"
             "Use 320x240, 640x480, 800x600 or 1280x720. See onion mjpg-streamer status.");
        return 0;
    }
    struct mode mode={640,480,0};
    if (preferences(CAMERA_CONFIG,&mode)) {
        fputs("Invalid camera settings. Run onion mjpg-streamer setup.\n",stderr);
        return 2;
    }
    if ((argc!=1 && (argc!=3 || strcmp(argv[1],"--resolution") ||
                     resolution(argv[2],&mode))) || isatty(STDOUT_FILENO)) return 2;
    int fd=open("/dev/video0",O_RDWR|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0 || flock(fd,LOCK_EX|LOCK_NB)<0) return 1;
    int rc=capture(fd,&mode);
    close(fd);
    return rc;
}
