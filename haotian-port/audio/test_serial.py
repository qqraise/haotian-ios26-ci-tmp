#!/usr/bin/env python3
"""Test production serial routing and failure short-circuiting without private firmware."""
from pathlib import Path
import re,subprocess,tempfile
root=Path(__file__).resolve().parent
source=(root/'haotian_cs35l43_play.inc').read_text()
m=re.search(r'static bool haotian_halo_configure_serial\([^;]+?\)\s*\{',source);assert m
end,depth=m.end(),1
while depth:
    depth+=(source[end]=='{')-(source[end]=='}');end+=1
function=source[m.start():end]
harness=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
struct hh_device { unsigned unused; };
static uint32_t regs[0x10000/4];
static unsigned calls,fail_at;
static bool hh_write32(struct hh_device *d,uint32_t r,uint32_t v) {
    (void)d;assert(r<0x10000 && !(r&3));
    if (++calls==fail_at) return false;
    regs[r/4]=v;return true;
}
static bool hh_update(struct hh_device *d,uint32_t r,uint32_t mask,uint32_t v) {
    return hh_write32(d,r,(regs[r/4]&~mask)|(v&mask));
}
PRODUCTION_FUNCTION
int main(void) {
    struct hh_device d={0};
    for (unsigned amp=0;amp<2;amp++) {
        memset(regs,0,sizeof(regs));calls=fail_at=0;
        regs[0x6000/4]=0x998b;regs[0x6808/4]=0x3f75;regs[0x6c04/4]=0x240;
        assert(haotian_halo_configure_serial(&d,amp));assert(calls==16);
        /* Stock driver PCM Source DSP selects TX5, not TX1 or raw ASP. */
        assert(regs[0x4c00/4]==0x36);
        assert(regs[0x4808/4]==0x20200000 && regs[0x4840/4]==32);
        assert(regs[0x4820/4]==(amp?0x401:0x200));
        assert(regs[0x4c40/4]==8 && regs[0x4c44/4]==8 && regs[0x4800/4]==0x10000);
        assert(regs[0x2014/4]==0);
        assert(regs[0x6000/4]==0x998b && regs[0x6808/4]==0x3f75 && regs[0x6c04/4]==0x240);
        for (unsigned n=1;n<=16;n++) {
            memset(regs,0,sizeof(regs));calls=0;fail_at=n;
            assert(!haotian_halo_configure_serial(&d,amp));assert(calls==n);
        }
    }
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='haotian-serial-test-') as t:
    t=Path(t);c=t/'serial.c';binary=t/'serial'
    c.write_text(harness.replace('PRODUCTION_FUNCTION',function))
    subprocess.run(['clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(c),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
print('PASS production serial route: stock DSP_TX5, unchanged slot/format/guard settings, all transfer failures stop')
