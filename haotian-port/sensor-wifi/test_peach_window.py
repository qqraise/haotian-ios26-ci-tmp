#!/usr/bin/env python3
"""Compile real transformed ath12k and MHI window helpers with traced MMIO.
Usage: test_peach_window.py <pinned-kernel-tree>
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from apply_kernel import lx_pci, mhi_fw


def extract(text, signature):
    start=text.index(signature)
    pos=text.index('{',start)+1
    depth=1
    while depth:
        depth+=(text[pos]=='{')-(text[pos]=='}')
        pos+=1
    return text[start:pos]


def run(code, directory, name):
    source=directory/(name+'.cpp'); binary=directory/name
    source.write_text(code)
    subprocess.run(['clang++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)


def main():
    root=Path(sys.argv[1])
    lx=lx_pci((root/'wifi/lx/ath12k/lx_pci.c').read_text())
    fw=mhi_fw((root/'xnu/files/bsd/dev/mhi/mhi_pcie_fw.c').read_text())
    assert 'if (u32_get_bits(version, GENMASK(11, 8)) != 2)' in lx
    assert lx==lx_pci(lx) and fw==mhi_fw(fw)
    assert 'bus.mem + WCN7850_WINDOW_REG' not in lx
    assert 'bar + WINDOW_REG' not in fw
    assert 'card_rd(GCC_PCIE_HOT_RST)' not in fw and 'card_wr(GCC_PCIE_HOT_RST' not in fw
    prelude=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
using u32=uint32_t; using u8=uint8_t;
#define __iomem
#define WCN7850_WINDOW_REG 0x310cu
#define PEACH_DEVICE 0x110eu
#define WINDOW_ENABLE_BIT 0x40000000u
#define WINDOW_VALUE_MASK 0x1f80000u
#define WINDOW_START 0x80000u
#define WINDOW_RANGE_MASK 0x7ffffu
#define PCI_MHIREGLEN_REG 0x1e0e100u
#define PCI_MHI_REGION_END 0x1e0effcu
static u8 memory[0x200000];
static struct {u8 *mem; u32 window;} bus={memory,~0u};
static u32 bus_window_reg=WCN7850_WINDOW_REG;
static u32 last_reg,last_value; static unsigned writes;
static u32 u32_get_bits(u32 value,u32 mask){return (value&mask)>>19;}
static void iowrite32(u32 value,u8 *address){last_reg=address-memory;last_value=value;++writes;}
static u32 ioread32(u8 *address){assert(u32(address-memory)==last_reg);return last_value;}
'''
    selection=next(line for line in lx.splitlines() if 'bus_window_reg = device_id ==' in line)
    lxmain=r'''
int main(){
 for(unsigned device:{0x110eu,0x1107u}){
  configure(device);bus.window=~0u;writes=0;
  assert(reach(0x1b00000)==memory+0x80000);
  assert(last_reg==(device==0x110e?0x3278u:0x310cu)&&last_value==0x40000036&&writes==1);
  assert(reach(0x1b00004)==memory+0x80004&&writes==1);
  assert(reach(0x1b80000)==memory+0x80000&&last_value==0x40000037&&writes==2);
  assert(reach(0x100)==memory+0x100&&writes==2);
  assert(reach(PCI_MHIREGLEN_REG+0x20)==memory+0x20&&writes==2);
 }
 puts("PASS real ath12k reach/probe: PEACH 3278, K90 310c, correct TCSR window, caching, direct/MHI bypass");
}
'''
    # The braced range-for needs initializer_list on standard C++ hosts.
    prelude='#include <initializer_list>\n'+prelude
    code=prelude+'\nstatic void configure(unsigned device_id){\n'+selection+'\n}\n'+extract(lx,'static u8 __iomem *\nreach(u32 offset)')+lxmain
    fprelude=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <initializer_list>
using vm_offset_t=uintptr_t;
#define WINDOW_REG 0x310cu
#define PEACH_REMAP_WINDOW_REG 0x3278u
#define GCC_PCIE_HOT_RST 0x1e40304u
#define PEACH_GCC_PCIE_HOT_RST 0x1e65304u
#define WINDOW_ENABLE 0x40000000u
#define WINDOW_START 0x80000u
static vm_offset_t bar=0x10000000;
static uint32_t window=UINT32_MAX,device;
static uint32_t offsets[8],values[8];static unsigned writes;
static uint32_t mhi_pcie_radio_device(){return device;}
static void wr(vm_offset_t address,uint32_t value){assert(writes<8);offsets[writes]=address-bar;values[writes++]=value;}
static uint32_t rd(vm_offset_t address){
 uint32_t off=address-bar;
 if(off==0x310c||off==0x3278)return writes?values[0]:0;
 assert(off==0x80000);return 0x200;
}
'''
    fmain=r'''
int main(){
 for(unsigned id:{0x110eu,0x1107u}){
  device=id;window=UINT32_MAX;writes=0;
  assert(card_rd(0x1b00000)==0x200);
  assert(writes==1&&offsets[0]==(id==0x110e?0x3278u:0x310cu)&&values[0]==0x40000036);
  assert(card_rd(0x1b00000)==0x200&&writes==1);
  window=UINT32_MAX;writes=0;card_wr(0x1b00000,0x12345678);
  assert(writes==2&&offsets[0]==(id==0x110e?0x3278u:0x310cu));
  assert(values[0]==0x40000036&&offsets[1]==0x80000&&values[1]==0x12345678);
  writes=0;card_wr(0x100,0x55);assert(writes==1&&offsets[0]==0x100&&values[0]==0x55);
  /* the hot reset: GCC 0x1e65304 on PEACH (QCC2072's map), 0x1e40304 on WCN7850 */
  writes=0;card_wr(card_hot_reset_register(),0x10);
  assert(writes==2&&values[0]==(0x40000000u|(id==0x110e?0x1e65304u:0x1e40304u)>>19)&&values[1]==0x10);
  assert(offsets[1]==0x80000u+((id==0x110e?0x1e65304u:0x1e40304u)&0x7ffff));
 }
 puts("PASS real MHI card_rd/card_wr: PEACH/K90 selectors, hot reset register, actual read/write offsets, cache and direct access");
}
'''
    fcode=fprelude+'\n'+'\n'.join(extract(fw,sig) for sig in ['static uint32_t\ncard_window_register(void)','static uint32_t\ncard_hot_reset_register(void)','static uint32_t\ncard_rd(uint32_t off)','static void\ncard_wr(uint32_t off, uint32_t value)'])+fmain
    with tempfile.TemporaryDirectory() as directory:
        run(code,Path(directory),'lx')
        run(fcode,Path(directory),'mhi')


if __name__=='__main__':main()
