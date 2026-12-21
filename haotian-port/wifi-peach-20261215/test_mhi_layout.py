#!/usr/bin/env python3
"""Run real generated MHI contexts; check haotian alignment/depth and K90 compatibility."""
from pathlib import Path
import subprocess
import sys
import tempfile

from apply_kernel import firmware


def main(root):
    source = (Path(root) / "xnu/files/bsd/dev/mhi/mhi_pcie_fw.c").read_text()
    source = firmware(source)
    assert firmware(source) == source
    contexts = source[source.index("#define CTX "):source.index("/* the host's half of the event rings")]
    macros = source[source.index("#define IPCR_MAX_ELEMENTS "):source.index("#define IPCR_BUFFER ")]
    arrays = "\n".join(line for line in source.splitlines() if "[IPCR_MAX_ELEMENTS]" in line)
    assert source.count("[IPCR_MAX_ELEMENTS]") == 5
    for statement in ("r->elements = IPCR_ELEMENTS;", "dma_alloc(IPCR_ELEMENTS * ELEMENT, &r->pa)",
                      "i < IPCR_ELEMENTS - 1"):
        assert statement in source
    prelude = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uintptr_t vm_offset_t;
static uint32_t device;
static uint32_t native_depth;
static uint32_t mhi_pcie_radio_device(void) { return device; }
static int PE_parse_boot_argn(const char *key,void *out,unsigned len) {
    assert(!strcmp(key,"pcie_ipcr64") && len==4);
    memcpy(out,&native_depth,4); return native_depth!=0;
}
static uint8_t regs[4096], storage[32768];
static vm_offset_t bar;
static uint32_t rd(vm_offset_t at) { uint32_t v; memcpy(&v,(void *)at,4); return v; }
static void wr(vm_offset_t at,uint32_t v) { memcpy((void *)at,&v,4); }
#define BAR_MAP 4096u
#define __builtin_arm_dsb(n) ((void)(n))
static uint64_t get64(const void *p) { uint64_t v; memcpy(&v,p,8); return v; }
'''
    tests = r'''
static void *volatile observed[5];
static void check(uint32_t id, uint64_t pa, uint32_t depth_option) {
    device=id; native_depth=depth_option; ctx_va=storage; ctx_pa=pa; bar=(uintptr_t)regs;
    memset(storage,0,sizeof(storage)); memset(regs,0,sizeof(regs));
    wr(bar+0x20,0x800); contexts(pa);
    const uint64_t initial=(CHANNELS*CTX+EVENT_RINGS*CTX+CTX+4095)&~4095u;
    for(unsigned i=0;i<EVENT_RINGS;i++) {
        uint8_t *c=ctx_va+CHANNELS*CTX+i*CTX;
        assert(get64(c+12)==ev_pa[i]); assert(get64(c+20)==ev_len[i]);
        assert(get64(c+28)==ev_pa[i]);
        assert(get64(c+36)==ev_pa[i]+ev_len[i]-ELEMENT);
        if(id==0x110e) assert(ev_pa[i]%ev_len[i]==0);
        assert(ev_pa[i]>=pa+initial && ev_pa[i]+ev_len[i]<=pa+sizeof(storage));
        uint64_t db=rd(bar+0x800+8*i)|((uint64_t)rd(bar+0x804+8*i)<<32);
        assert(db==get64(c+36));
        if(i) assert(ev_pa[i]>=ev_pa[i-1]+ev_len[i-1]);
    }
    assert(cmd_pa>=ev_pa[1]+ev_len[1]);
    assert(cmd_pa+CMD_ELEMENTS*ELEMENT<=pa+sizeof(storage));
    if(id==0x1107) {
        assert(ev_pa[0]==pa+initial);
        assert(ev_pa[1]==pa+initial+ev_len[0]);
        assert(cmd_pa==pa+initial+ev_len[0]+ev_len[1]);
        assert(IPCR_ELEMENTS==16);
    } else assert(IPCR_ELEMENTS==(depth_option==1 ? 64u : 16u));
    assert(sizeof(dl_buffer)/sizeof(*dl_buffer)==64);
    assert(sizeof(ul_buffer)/sizeof(*ul_buffer)==64);
    assert(sizeof(dl_buffer_pa)/sizeof(*dl_buffer_pa)==64);
    assert(sizeof(ul_buffer_pa)/sizeof(*ul_buffer_pa)==64);
    assert(sizeof(dl_at)/sizeof(*dl_at)==64);
    observed[0]=dl_buffer+IPCR_ELEMENTS-1;
    observed[1]=ul_buffer+IPCR_ELEMENTS-1;
    observed[2]=dl_buffer_pa+IPCR_ELEMENTS-1;
    observed[3]=ul_buffer_pa+IPCR_ELEMENTS-1;
    observed[4]=dl_at+IPCR_ELEMENTS-1;
}
int main(void) {
    for(uint32_t flag=0;flag<=2;flag++) {
        check(0x110e,0xcbf88000,flag); check(0x1107,0xcbf88000,flag);
        check(0x110e,0x18000000,flag); check(0x1107,0x18000000,flag);
    }
    return 0;
}
'''
    full = prelude + contexts + macros + "\n" + arrays + tests
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp)
        for name, text in (
            ("real", full),
            ("unaligned", full.replace("cur = (cur + ev_len[i] - 1) & ~(ev_len[i] - 1);", "(void)cur;")),
            ("depth16", full.replace("IPCR_MAX_ELEMENTS : 16u", "16u : 16u")),
        ):
            c, exe = p / (name + ".c"), p / name
            c.write_text(text)
            subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=address,undefined", str(c), "-o", str(exe)], check=True)
            result = subprocess.run([str(exe)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            assert (result.returncode == 0) == (name == "real"), name
    print("PASS actual MHI contexts: PEACH ring-length alignment, 64 IPCR elements, K90 preserved, both regressions rejected")


if __name__ == "__main__":
    main(sys.argv[1])
