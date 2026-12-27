// SPDX-License-Identifier: GPL-2.0-only
// Exercise the real frame reader with a small file standing in for a UVC buffer.
#include <assert.h>
#include <stdarg.h>
#include <stdlib.h>
#define main omega_camera_main
#include "../src/omega-camera.c"
#undef main

static unsigned rate, width, height, queued, starts, stops, flags;
static int frame_error, skip_rate, corrupt, oversized, reject_rate;
static const unsigned char jpeg[]={0xff,0xd8,1,2,3,0xff,0xd9};

int __wrap_ioctl(int fd, unsigned long request, ...) {
    assert(fd>=0);
    va_list args;
    va_start(args,request);
    void *p=va_arg(args,void *);
    va_end(args);
    switch (request) {
        case VIDIOC_QUERYCAP: {
            struct v4l2_capability *cap=p;
            cap->capabilities=V4L2_CAP_DEVICE_CAPS;
            cap->device_caps=flags;
            break;
        }
        case VIDIOC_S_FMT: {
            struct v4l2_format *fmt=p;
            assert(fmt->fmt.pix.pixelformat==V4L2_PIX_FMT_MJPEG);
            width=fmt->fmt.pix.width; height=fmt->fmt.pix.height;
            fmt->fmt.pix.sizeimage=oversized ? 3*MAX_BYTES : 4096;
            break;
        }
        case VIDIOC_G_PARM: {
            if (skip_rate) return -1;
            struct v4l2_streamparm *opt=p;
            opt->parm.capture.capability=V4L2_CAP_TIMEPERFRAME;
            break;
        }
        case VIDIOC_S_PARM: {
            struct v4l2_streamparm *opt=p;
            assert(opt->parm.capture.timeperframe.numerator==1);
            if (reject_rate) return -1;
            rate=opt->parm.capture.timeperframe.denominator;
            break;
        }
        case VIDIOC_REQBUFS: {
            struct v4l2_requestbuffers *req=p;
            assert(req->count==3 && req->memory==V4L2_MEMORY_MMAP);
            req->count=1;
            break;
        }
        case VIDIOC_QUERYBUF: {
            struct v4l2_buffer *b=p;
            b->length=4096;
            b->m.offset=0;
            break;
        }
        case VIDIOC_QBUF: ++queued; break;
        case VIDIOC_STREAMON: ++starts; break;
        case VIDIOC_DQBUF: {
            struct v4l2_buffer *b=p;
            assert(queued);
            --queued;
            b->bytesused=corrupt ? 4 : sizeof(jpeg)+8;
            if (frame_error) b->flags=V4L2_BUF_FLAG_ERROR;
            break;
        }
        case VIDIOC_STREAMOFF: ++stops; queued=0; break;
        default: assert(0);
    }
    return 0;
}

int main(void) {
    char name[]="/tmp/omega-camera-test-XXXXXX";
    int fd=mkstemp(name);
    assert(fd>=0);
    const char valid[]="320x240 10\n";
    assert(write(fd,valid,sizeof(valid)-1)==(ssize_t)sizeof(valid)-1);
    struct mode mode={640,480,0};
    assert(preferences(name,&mode)==0);
    assert(mode.width==320 && mode.height==240 && mode.fps==10);
    const char *bad[]={"", "320x240 -1\n", "320x240 31\n", "1600x900 5\n",
                       "320x240 5\nother", "1280x720 5", "320x240 0 1\n"};
    for (unsigned i=0; i<sizeof(bad)/sizeof(bad[0]); i++) {
        assert(ftruncate(fd,0)==0);
        assert(pwrite(fd,bad[i],strlen(bad[i]),0)==(ssize_t)strlen(bad[i]));
        assert(preferences(name,&mode)<0);
    }
    assert(unlink(name)==0);
    assert(preferences(name,&mode)==0);
    assert(resolution("640x480",&mode)==0);
    assert(resolution("800x600",&mode)==0);
    assert(resolution("1280x720",&mode)==0);
    assert(resolution("640x480x",&mode)<0);
    assert(ftruncate(fd,4096)==0);
    unsigned char data[4096]={0};
    memcpy(data,jpeg,sizeof(jpeg));
    assert(pwrite(fd,data,sizeof(data),0)==(ssize_t)sizeof(data));
    assert(capture(fd,&mode)==1);  // missing streaming capability
    flags=V4L2_CAP_VIDEO_CAPTURE|V4L2_CAP_STREAMING;
    oversized=1;
    assert(capture(fd,&mode)==1 && !starts);
    oversized=0;
    assert(capture(fd,&mode)==0 && rate==10);
    assert(width==1280 && height==720 && starts==stops);
    rate=0;
    skip_rate=1;
    assert(capture(fd,&mode)==0 && rate==0);
    skip_rate=0;
    reject_rate=1;
    assert(capture(fd,&mode)==0 && rate==0);
    reject_rate=0;
    frame_error=1;
    assert(capture(fd,&mode)==1);
    frame_error=0;
    corrupt=1;
    assert(capture(fd,&mode)==1);
    assert(starts==stops && stops==5 && !queued);
    close(fd);
    return 0;
}
