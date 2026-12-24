/* Host boundary for production amplifier state-machine tests. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define NSEC_PER_MSEC 1000000
#define Z_WAITOK 0
#define LCK_GRP_DECLARE(name,label) int name __attribute__((unused))
#define LCK_MTX_DECLARE(name,group) int name
static int test_bus_lock,*amp_lock=&test_bus_lock;
static bool bus_locked,play_locked;
static uint64_t test_time;
static uint32_t transactions,fail_transaction,global_enables;
static bool gpio_state[300];
static int dsp_failure=-1;
static bool heartbeat_stalled;
static bool program_corrupted;
static uint32_t test_program_verify,program_reads;
static uint32_t test_diagnostic_enabled=1;
static uint32_t test_diagnostic_input_address,test_diagnostic_input_reads;
static bool PE_parse_boot_argn(const char *name,void *value,unsigned size) {
    if (!strcmp(name,"haotian_audio_diag")) {
        assert(size==sizeof(uint32_t));*(uint32_t *)value=test_diagnostic_enabled;return true;
    }
    assert(!strcmp(name,"haotian_audio_pm_verify") && size==sizeof(test_program_verify));
    memcpy(value,&test_program_verify,size);return true;
}
struct test_chip {
    uint8_t xp[24576],yp[6144];
    uint8_t pm[20460];
    uint32_t xm[8192],ym[2048];
    uint32_t reg_address[256],reg_value[256],reg_count;
};
static struct test_chip chips[2];
static void lck_mtx_lock(int *lock) {
    if (lock==amp_lock) { assert(!bus_locked);bus_locked=true; }
    else { assert(!play_locked && !bus_locked);play_locked=true; }
}
static void lck_mtx_unlock(int *lock) {
    if (lock==amp_lock) { assert(bus_locked);bus_locked=false; }
    else { assert(play_locked && !bus_locked);play_locked=false; }
}
static bool gpio_map_locked(void) { assert(bus_locked);return true; }
static void gpio_push_pull(unsigned pin,bool value) {
    assert(bus_locked && (pin==67 || pin==107 || pin==108));gpio_state[pin]=value;
}
static void delay_for_interval(unsigned interval,unsigned unit) { test_time+=(uint64_t)interval*unit; }
static uint64_t mach_absolute_time(void) { return test_time; }
static void absolutetime_to_nanoseconds(uint64_t t,uint64_t *ns) { *ns=t; }
static void *kalloc_data(unsigned n,int flags) { (void)flags;return calloc(1,n); }
static void kfree_data(void *p,unsigned n) { (void)n;free(p); }

#include "haotian_halo.h"
static uint32_t *test_register(struct test_chip *c,uint32_t reg) {
    for (unsigned i=0;i<c->reg_count;i++) if (c->reg_address[i]==reg) return c->reg_value+i;
    assert(c->reg_count<256);
    unsigned i=c->reg_count++;c->reg_address[i]=reg;c->reg_value[i]=0;return c->reg_value+i;
}
static uint32_t test_read(struct test_chip *c,uint32_t reg) {
    if (test_diagnostic_input_address && reg==test_diagnostic_input_address)
        test_diagnostic_input_reads++;
    if (reg==0) return 0x35a42;
    if (reg==4) return 0xa1;
    if (reg>=0x3800000 && reg<0x3804fec) {
        program_reads++;
        uint32_t value=hh_be32(c->pm+(reg-0x3800000));
        return value ^ (program_corrupted && reg==0x3800040 ? 1u : 0u);
    }
    if (reg==0x2800fac && !heartbeat_stalled) {
        uint32_t word=(reg-0x2800000)/4,value=++c->xm[word];
        for (unsigned j=0;j<3;j++) c->xp[(word*3+j)^3]=(uint8_t)(value>>(8*j));
    }
    if (reg>=0x2800000 && reg<0x2808000) return c->xm[(reg-0x2800000)/4];
    if (reg>=0x3400000 && reg<0x3402000) return c->ym[(reg-0x3400000)/4];
    return *test_register(c,reg);
}
static void test_memory(struct test_chip *c,uint32_t reg,const uint8_t *p,unsigned n) {
    if (reg>=0x3800000 && reg+n<=0x3804fec) {
        /* Stock cold-load state must be explicit before uploading PM. */
        assert((test_read(c,0x2bc1000)&0x81)==0x80);
        memcpy(c->pm+(reg-0x3800000),p,n);return;
    }
    uint8_t *packed;uint32_t *words;unsigned base,unpacked,count;
    if ((reg>=0x2000000 && reg<0x2006000) || (reg>=0x2800000 && reg<0x2808000)) {
        packed=c->xp;words=c->xm;base=0x2000000;unpacked=0x2800000;count=8192;
    } else {
        packed=c->yp;words=c->ym;base=0x2c00000;unpacked=0x3400000;count=2048;
    }
    if (reg<unpacked) {
        assert(reg>=base && reg-base+n<=count*3);memcpy(packed+reg-base,p,n);
        for (unsigned i=0;i<count;i++) words[i]=(uint32_t)packed[(i*3)^3] |
            (uint32_t)packed[(i*3+1)^3]<<8 | (uint32_t)packed[(i*3+2)^3]<<16;
    } else {
        assert(reg>=unpacked && reg-unpacked+n<=count*4);
        for (unsigned i=0;i<n/4;i++) {
            unsigned word=(reg-unpacked)/4+i;uint32_t value=hh_be32(p+4*i);words[word]=value;
            for (unsigned j=0;j<3;j++) packed[(word*3+j)^3]=(uint8_t)(value>>(8*j));
        }
    }
}
static void test_write(struct test_chip *c,uint32_t reg,const uint8_t *p,unsigned n) {
    if ((reg>=0x2000000 && reg<0x2006000) || (reg>=0x2800000 && reg<0x2808000) ||
        (reg>=0x2c00000 && reg<0x2c01800) || (reg>=0x3400000 && reg<0x3402000) ||
        (reg>=0x3800000 && reg<0x3804fec)) { test_memory(c,reg,p,n);return; }
    assert(n==4);uint32_t value=hh_be32(p);
    if (reg==0x10010) { *test_register(c,reg)&=~value;return; }
    *test_register(c,reg)=value;
    uint32_t state_address=0,state=0;
    if (reg==0x2bc1000 && (value&0x201)==0x201) {
        assert(value&0x80);
        state_address=0x2800fa8;state=2;
        const uint8_t pointer[4]={0,1,0x30,4};
        test_memory(c,0x2807404,pointer,4);test_memory(c,0x2807408,pointer,4);
    }
    if (reg==0x13020 && value==0x0b000001) {
        state_address=0x280105c;
        state=(c==&chips[dsp_failure<0?0:dsp_failure] && dsp_failure>=0)?3:2;
    }
    if (reg==0x13020 && value==0x0b000002) state_address=0x280105c;
    if (state_address) {
        uint8_t word[4]={0,0,0,(uint8_t)state};test_memory(c,state_address,word,4);
    }
    if (reg==0x2014 && !value) *test_register(c,0x10010)|=0x10000;
    if (reg==0x2014 && value) global_enables++;
}
static bool haotian_amp_identity_xfer(uint8_t address,const uint8_t *w,size_t wn,uint8_t *r,size_t rn) {
    assert(play_locked && !bus_locked && wn>=4 && (address==0x42 || address==0x40));
    transactions++;if (fail_transaction && transactions==fail_transaction) return false;
    struct test_chip *c=&chips[address==0x42?0:1];uint32_t reg=hh_be32(w);
    if (rn) {
        assert(wn==4 && rn==4);uint32_t value=test_read(c,reg);
        for (unsigned i=0;i<4;i++) r[i]=(uint8_t)(value>>(24-8*i));
    } else {
        assert(wn<=132 && wn>4);test_write(c,reg,w+4,(unsigned)wn-4);
    }
    return true;
}

/* PRODUCTION_PLAY */

int main(int argc,char **argv) {
    assert(argc==3);
    test_diagnostic_enabled=strcmp(argv[2],"diagnostic-off")!=0;
    test_program_verify=!strcmp(argv[2],"normal-verify") || !strcmp(argv[2],"program-corruption");
    FILE *f=fopen(argv[1],"rb");assert(f);
    assert(fread(haotian_fw_slot,1,HH_CAPACITY,f)==HH_CAPACITY);fclose(f);
    if (!strcmp(argv[2],"bad-bundle")) {
        haotian_fw_slot[128]^=1;
        assert(!haotian_play_init() && transactions==0 && global_enables==0);
    } else if (!strcmp(argv[2],"program-corruption")) {
        program_corrupted=true;
        assert(!haotian_play_init() && haotian_play_failed && global_enables==0);
        assert(program_reads==17);
        assert(!gpio_state[107] && !gpio_state[108]);
    } else if (!strcmp(argv[2],"load-failure")) {
        fail_transaction=70;
        assert(!haotian_play_init() && haotian_play_failed && global_enables==0);
        assert(!gpio_state[107] && !gpio_state[108]);
        unsigned n=transactions;assert(!haotian_play_init() && transactions==n);
    } else {
        assert(haotian_play_init() && haotian_play_probe());
        uint32_t diagnostic_address=0;
        assert(haotian_diagnostic_control(&haotian_halo[0],"CLOCK_OK",&diagnostic_address));
        assert(diagnostic_address>=0x2800000 && diagnostic_address<0x2808000);
        assert(!haotian_diagnostic_control(&haotian_halo[0],"missing_control",&diagnostic_address));
        assert(program_reads==(test_program_verify?9950u:0u));
        assert(global_enables==0 && !haotian_play_powered);
        assert((test_read(&chips[0],0x6000)&0x3ff8)==0 &&
               (test_read(&chips[1],0x6000)&0x3ff8)==0);
        assert(test_read(&chips[0],0x28033f4)==haotian_bundle.cal[0]);
        assert(test_read(&chips[1],0x28033f4)==haotian_bundle.cal[1]);
        assert(test_read(&chips[0],0x4820)==0x200 && test_read(&chips[1],0x4820)==0x401);
        assert(test_read(&chips[0],0x4800)==0x10000 && test_read(&chips[1],0x4800)==0x10000);
        assert(test_read(&chips[0],0x4c00)==0x36 && test_read(&chips[1],0x4c00)==0x36);
        if (!strcmp(argv[2],"preflight-mpu")) {
            *test_register(&chips[0],0x10018)=0x190040;
            *test_register(&chips[0],0x2bc3100)=0x1234;
            assert(!haotian_play_power(true) && haotian_play_failed);
            assert(global_enables==0 && !gpio_state[107] && !gpio_state[108]);
            assert(test_read(&chips[0],0x10018)==0x190040);
            assert(test_read(&chips[0],0x2bc3100)==0x1234);
        } else if (!strcmp(argv[2],"second-amp-failure")) {
            dsp_failure=1;
            assert(!haotian_play_power(true) && haotian_play_failed);
            assert(!gpio_state[107] && !gpio_state[108] && !haotian_play_powered);
        } else {
            /* No volume ioctl: the feeder defaults to unmuted playback. */
            assert(haotian_play_power(true) && haotian_play_powered && global_enables==2);
            assert((test_read(&chips[0],0x6000)&0x3ff8)==817*8 &&
                   (test_read(&chips[1],0x6000)&0x3ff8)==817*8);
            haotian_play_volume(0,true);
            assert((test_read(&chips[0],0x6000)&0x3ff8)==0 && (test_read(&chips[1],0x6000)&0x3ff8)==0);
            if (!strcmp(argv[2],"mailbox-error") || !strcmp(argv[2],"mailbox-wrap")) {
                bool wrap=!strcmp(argv[2],"mailbox-wrap");
                const uint8_t wp[4]={0,1,0x30,8},rp[4]={0,1,0x30,wrap?0x1c:4};
                test_memory(&chips[0],0x2807404,wp,4);test_memory(&chips[0],0x2807408,rp,4);
                *test_register(&chips[0],0x13004)=wrap?0x0d000001:0x0c000001;
                *test_register(&chips[0],0x1301c)=0x0a000000;
                test_time+=100000000;
                assert(haotian_audio_health()==wrap);
                if (wrap) assert(test_read(&chips[0],0x2807408)==0x13008);
                else assert(haotian_play_failed && !gpio_state[107] && !gpio_state[108]);
            } else if (!strcmp(argv[2],"heartbeat-stall")) {
                heartbeat_stalled=true;
                for (unsigned i=0;i<4 && !haotian_play_failed;i++) {
                    test_time+=100000000;(void)haotian_audio_health();
                }
                assert(haotian_play_failed && !gpio_state[107] && !gpio_state[108]);
            } else if (!strcmp(argv[2],"diagnostic-window") || !strcmp(argv[2],"diagnostic-off")) {
                const char *const telemetry[]={"AUDIO_IN_MAX","INVALID_STRM_CNT","ACT_BOOT_CNT",
                    "PM_CUR_STATE","PCL_GAIN_MIN","EXCUR_GAIN_MAX"};
                for (unsigned c=0;c<sizeof(telemetry)/sizeof(telemetry[0]);c++) {
                    uint32_t address=0;
                    assert(haotian_diagnostic_control(&haotian_halo[0],telemetry[c],&address));
                    assert(address>=0x2800000 && address<0x2808000 && !(address&3));
                    if (c==0) test_diagnostic_input_address=address;
                }
                /* A short first playback must produce a snapshot by its first
                 * health check, rather than waiting until its final segment. */
                for (unsigned i=0;i<16;i++) {
                    test_time+=100000000;assert(haotian_audio_health());
                    unsigned expected=i<3?1:i<6?2:i<9?3:4;
                    unsigned polls=(i+1)<12?(i+1):12;
                    assert(haotian_diagnostic_count==(test_diagnostic_enabled?expected:0));
                    assert(haotian_input_poll_count==(test_diagnostic_enabled?polls:0));
                    assert(test_diagnostic_input_reads==(test_diagnostic_enabled?(2*polls+2*expected):0));
                }
                assert(haotian_play_power(false));
                test_time+=100000000;assert(haotian_audio_health());
                assert(haotian_diagnostic_count==(test_diagnostic_enabled?4:0));
            } else if (!strcmp(argv[2],"thermal-fault")) {
                *test_register(&chips[1],0x10010)|=0x04000000;test_time+=100000000;
                assert(!haotian_audio_health() && haotian_play_failed);
                assert(haotian_diagnostic_count==0);
                assert(!gpio_state[107] && !gpio_state[108]);
            } else if (!strcmp(argv[2],"mute-bus-failure")) {
                fail_transaction=transactions+1;haotian_play_volume(0,false);
                assert(haotian_play_failed && !gpio_state[107] && !gpio_state[108]);
            } else {
                for (unsigned i=0;i<5;i++) { test_time+=100000000;assert(haotian_audio_health()); }
                assert(haotian_play_power(false) && !haotian_play_powered);
                assert(test_read(&chips[0],0x2014)==0 && test_read(&chips[1],0x2014)==0);
                assert(haotian_play_power(true));assert(haotian_play_power(false));
            }
        }
    }
    if (haotian_fw_copy) kfree_data(haotian_fw_copy,HH_CAPACITY);
    assert(!play_locked && !bus_locked);
    printf("PASS protected amplifier state machine: %s\n",argv[2]);return 0;
}
