"""Build a local harness around the public Onion loader's Kermit receiver and LZMA code."""

import subprocess
import sys
from pathlib import Path

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "scripts"))
from kermit_omega import send_kermit, verify_image

src = base / "build/omega2-bootloader-master"
target = base / "build"
cmd = (src / "common/cmd_load.c").read_text()
defs = cmd[
    cmd.index("#define XON_CHAR") : cmd.index(
        "int do_load_serial_bin (cmd_tbl_t", cmd.index("#define XON_CHAR")
    )
]
core = cmd[
    cmd.index("void send_pad (void)\n{") : cmd.index(
        "#endif\t/* CFG_CMD_LOADB */", cmd.index("static int k_recv (void)\n{")
    )
]
pre = r"""
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#define getc() getchar()
#define putc(c) putchar(c)
"""
post = r"""
extern int lzmaBuffToBuffDecompress(char*,int*,char*,int);
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    unsigned char *file=calloc(1,16<<20);
    unsigned char *kernel=calloc(1,16<<20);
    set_kerm_bin_mode((unsigned long*)file);
    int n=k_recv();
    if(n<65 || n>8000000) return 1;
    int size=0;
    FILE *fp=fopen("build/received.uImage","wb");
    fwrite(file,1,n,fp);
    fclose(fp);
    if(lzmaBuffToBuffDecompress((char*)kernel,&size,(char*)file+64,n-64))return 2;
    fp=fopen("build/received.bin","wb");
    fwrite(kernel,1,size,fp);
    fclose(fp);
    fprintf(stderr,"Legacy decoder unpacked %d bytes\n",size);
    return 0;
}
"""
(target / "onion-rx-test.c").write_text(pre + defs + core + post)
(target / "LzmaDecode.h").write_bytes((src / "include/LzmaDecode.h").read_bytes())
(target / "LzmaDecode.c").write_bytes((src / "lib_generic/LzmaDecode.c").read_bytes())
subprocess.run(
    [
        "gcc",
        "-O2",
        "-include",
        "string.h",
        "-funsigned-char",
        "build/onion-rx-test.c",
        "build/LzmaDecode.c",
        "-o",
        "build/onion-rx-test",
    ],
    check=True,
    cwd=base,
)
blob = verify_image(base / "out/omega2s-7.4-ram.uImage")


class Link:
    def __init__(self, proc):
        self.proc = proc
        self.buf = b""
        self.corrupted = False
        self.ack_lost = False

    def send(self, pkt):
        if not self.corrupted and pkt[3:4] == b"D":
            pkt = pkt[:10] + bytes([32 + (pkt[10] + 7) % 91]) + pkt[11:]
            self.corrupted = True
        self.proc.stdin.write(pkt)
        self.proc.stdin.flush()

    def read_to(self, regex, timeout):
        reply = b""
        while not reply.endswith(b"\r"):
            b = self.proc.stdout.read(1)
            if not b or len(reply) > 40:
                raise RuntimeError("Invalid packet " + repr(reply))
            reply += b
        if reply[2] == 41 and not self.ack_lost:
            self.ack_lost = True
            raise TimeoutError("simulated ACK loss")
        return reply


p = subprocess.Popen(
    ["build/onion-rx-test"], cwd=base, stdin=subprocess.PIPE, stdout=subprocess.PIPE
)
try:
    count = send_kermit(Link(p), blob, print)
    assert count == 2, count
    assert p.wait(timeout=4) == 0
    assert (target / "received.uImage").read_bytes() == blob
    assert (target / "received.bin").read_bytes() == (
        target / "omega-linux.bin"
    ).read_bytes()
    print("PASS: all image bytes, retries, and legacy Onion LZMA decode")
finally:
    if p.poll() is None:
        p.terminate()
