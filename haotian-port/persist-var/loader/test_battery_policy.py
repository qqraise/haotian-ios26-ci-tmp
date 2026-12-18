#!/usr/bin/env python3
"""Compile the actual loader parser and per-run start/cache/poll control blocks."""
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent


def block(text, anchor):
    start=text.index(anchor);p=text.index('{',start)+1;depth=1
    while depth:
        depth+=(text[p]=='{')-(text[p]=='}');p+=1
    return text[start:p]


def main():
    layout=(HERE/'loader_05_layout_run_kernel.inc').read_text()
    watch=(HERE/'loader_03_ufs_block_watch.inc').read_text()
    survey=(HERE/'loader_02_platform_cpu_ufs_survey.inc').read_text()
    formatter=block((HERE/'loader_01_base_log_dt.inc').read_text(),'static void\nprint(const char *fmt, ...)')
    assert '#include "battery_policy.h"' in (HERE/'loader.c').read_text()
    assert 'if (!charger_enabled || !charger_poll_allowed)' in survey
    start=layout[layout.index('\tint loader_battery_on = loader_battery_start_requested('):layout.index('\tif (low_dma_requested && low_dma == 0)')]
    export=block(layout,'\tif (loader_battery_on) {\n\t\tstatic const char prefix[] = "battery_shared_pa=0x";')
    poll=block(watch,'\tif (charger_poll_allowed && charger_enabled && seconds_since(*last_battery) >= 5 && hc_list_is_uefis())')
    prelude=r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define BOOT_LINE_LENGTH 1024
#define READ_SYSREG(x) 100u
static int charger_enabled,charger_poll_allowed=1;
static unsigned starts,polls;
static char charger_shared;
static char log_line[1024];static unsigned log_len;
static void put_char(char c){assert(log_len+1<sizeof(log_line));log_line[log_len++]=c;log_line[log_len]=0;}
/* ACTUAL_FORMATTER */
static void charger_start(void){++starts;charger_enabled=1;}
static void charger_poll(void){++polls;}
static int hc_list_is_uefis(void){return 1;}
static uint64_t seconds_since(uint64_t value){(void)value;return 6;}
static int sm8750;
static int platform_is_sm8750(void){return sm8750;}
static int battery_requested,loader_battery_mode;
static void execute(int kernel_battery,int mode,char *output){
 battery_requested=kernel_battery;loader_battery_mode=mode;log_len=0;log_line[0]=0;
'''
    mid=r'''
 struct {char commandLine[BOOT_LINE_LENGTH];} args={0},*ba=&args;
 unsigned n=0;
'''
    mid2=r'''
 memcpy(output,args.commandLine,n);output[n]=0;
}
static void tick(void){uint64_t last=0,*last_battery=&last;
'''
    checks=r'''
}
int main(void){
 int mode=99;char cache[1024];
 assert(loader_battery_parse("battery=1 battery_readonly=1",&mode)&&mode==-1);
 assert(loader_battery_parse("battery=1 loader_battery=0",&mode)&&mode==0);
 assert(loader_battery_parse("loader_battery=1 battery=0",&mode)&&mode==1);
 assert(loader_battery_parse(" xloader_battery=0 battery=1 ",&mode)&&mode==-1);
 for(sm8750=0;sm8750<=1;sm8750++)for(unsigned kernel=0;kernel<=1;kernel++)for(int m=-1;m<=1;m++){
  starts=polls=0;charger_enabled=0;execute(kernel,m,cache);tick();
  // haotian/annibale: battery=1 alone must never start the EFI service under a running kernel.
  int requested=m<0?(int)kernel&&!sm8750:m;
  assert(starts==(unsigned)requested&&polls==(unsigned)requested);
  assert((strstr(cache,"battery_shared_pa=0x")!=NULL)==requested);
 }
 // Reusing an already initialized loader: explicit off stops new calls/polls.
 starts=polls=0;charger_enabled=1;sm8750=0;execute(1,0,cache);tick();
 assert(starts==0&&polls==0&&cache[0]==0&&charger_enabled==1);
 assert(strstr(log_line,"loader policy disabled, kernel battery=1, EFI queries allowed=0"));
 // Absent option keeps even the historical initialized-service behaviour.
 execute(0,-1,cache);tick();assert(starts==0&&polls==1);
 // ... but not on SM8750, where a service left initialized by an earlier run stays unpolled.
 sm8750=1;starts=polls=0;execute(1,-1,cache);tick();assert(starts==0&&polls==0&&cache[0]==0);
 assert(strstr(log_line,"loader policy kernel-owned, kernel battery=1, EFI queries allowed=0"));
 const char *bad[]={"loader_battery=","loader_battery=2","loader_battery=01","loader_battery=0x", "loader_battery=-1","loader_battery=0 loader_battery=1","loader_battery=1 loader_battery=1"};
 for(unsigned i=0;i<sizeof(bad)/sizeof(bad[0]);i++){mode=99;assert(!loader_battery_parse(bad[i],&mode)&&mode==99);}
 assert(!loader_battery_parse(NULL,&mode));assert(!loader_battery_parse("",NULL));
 // All short malformed input lengths under ASan exercise prefix bounds.
 char input[32];for(unsigned n=0;n<sizeof(input);n++){memset(input,'x',n);input[n]=0;assert(loader_battery_parse(input,&mode));}
 puts("PASS loader EFI battery policy: 2x2 plus default, strict parser, no start/poll/cache when off, stale-state isolation, SM8750 default off, other platforms unchanged");
}
'''
    code=(HERE/'battery_policy.h').read_text()+prelude.replace('/* ACTUAL_FORMATTER */',formatter)+start+mid+export+mid2+poll+checks
    with tempfile.TemporaryDirectory() as directory:
        source=Path(directory)/'policy.c';binary=Path(directory)/'policy'
        source.write_text(code)
        subprocess.run(['clang','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(source),'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


if __name__=='__main__':main()
