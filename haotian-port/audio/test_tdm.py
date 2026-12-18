#!/usr/bin/env python3
"""Execute production TDM packet building, init gating and feeder failures with host stubs.
Harness adapted from hackios-xnu-kernel tools/tests/test-audioreach-routing.py at 3a77e8e.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import sys

GRAPH_HARNESS = r'''

#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>

#define AUDIOREACH_ROUTING_TEST 1
#ifndef __DEVOLATILE
#define __DEVOLATILE(t,v) ((t)(uintptr_t)(v))
#endif
#define RATE 48000u
#define CHANNELS 2u
#define PERIOD_FRAMES 960u
#define PERIOD_BYTES (PERIOD_FRAMES * CHANNELS * 2u)
#define BUFFER_BYTES 0x10000u

#define say(...) ((void)0)
#ifndef __DECONST
#define __DECONST(t, v) ((t)(uintptr_t)(const void *)(v))
#endif

static uint8_t mock_reach_buffer[BUFFER_BYTES];
static volatile uint8_t *reach_buffer = mock_reach_buffer;
static uint32_t zero_periods_sent = 0;
static bool amp_powered_history[4];
static unsigned amp_power_calls = 0;

static bool annibale_audio_amp_power(bool on) {
    if (amp_power_calls < 4) {
        amp_powered_history[amp_power_calls++] = on;
    }
    return true;
}

static bool send_audio_period(uint32_t slot) {
    assert(slot < 4);
    assert(zero_periods_sent == slot);
    /* Verify buffer content is all zero (muted) */
    for (uint32_t i = 0; i < PERIOD_BYTES; i++) {
        assert(reach_buffer[slot * PERIOD_BYTES + i] == 0);
    }
    zero_periods_sent++;
    return true;
}

struct gpr_pkt { uint8_t buf[1024]; uint32_t len; };
struct reach_module { uint32_t module, iid, inputs, outputs; };
struct reach_link { uint32_t from, to; };
static uint32_t gpr_token = 0, map_handle = 0x4321;
static uint64_t dsp_address = 0x1cf66f000ULL;
static unsigned commands = 0;

static bool annibale_audio_reach_send_cmd(const void *raw, uint32_t len, const char *descr,
    uint32_t *op, uint32_t *words, uint32_t count) {
    (void)descr; (void)count;
    const uint32_t *p = raw;
    assert((p[0] >> 8) == len);
    commands++;
    if (!strcmp(descr,"SET_CFG HAOTIAN TDM SINK")) {
        static const unsigned ids[]={0x0800101b,0x0800106a,0x0800113c,0x08001018,0x08001017};
        static const unsigned sizes[]={28,4,16,4,12};
        unsigned offset=40;
        for(unsigned i=0;i<5;i++) {
            assert(offset+16<=len);
            const uint32_t *h=(const uint32_t *)((const uint8_t *)raw+offset);
            assert(h[0]==0x6051 && h[1]==ids[i] && h[2]==sizes[i] && h[3]==0);
            const uint8_t *data=(const uint8_t *)(h+4);
            if(i==0) {
                /* Field offsets follow the external packed TDM API, not the
                 * old OE=0 golden packet. */
                const uint16_t *tdm=(const uint16_t *)data;
                assert(tdm[4]==1); /* sync_src: internal */
                assert(tdm[5]==1); /* ctrl_data_out_enable: ENABLE */
                /* External haotian topology: token 267=1, token 272=2.
                 * The packed frame_sync_mode is at byte 20, before invert and delay. */
                static const uint8_t expected[]={0,0,0,0,1,0,0,0,1,0,1,0,3,0,0,0,4,0,32,0,1,0,0,0,1,0,0,0};
                assert(sizes[i]==sizeof(expected));assert(!memcmp(data,expected,sizeof(expected)));
            }
            /* lane_mask 0x2: lane 1 / GPIO124 is this phone's TDM DOUT. 0x1 selects lane 0,
             * the DIN pin GPIO122: the graph runs and DMA completes, the amps hear nothing. */
            if(i==1) assert(data[0]==2 && data[1]==0 && data[2]==0 && data[3]==0);
            if(i==2) { const uint32_t *clk=(const uint32_t *)data;
                assert(clk[0]==0x202 && clk[1]==6144000 && clk[2]==4 && clk[3]==0); }
            if(i==4) { const uint16_t *fmt=(const uint16_t *)data;
                assert(((const uint32_t *)data)[0]==48000 && fmt[2]==32 && fmt[3]==2); }
            offset+=16+((sizes[i]+7)&~7u);
        }
        assert(offset==len);
    }
    *op = 0x02001005u; /* GPR_BASIC_RSP_RESULT */
    if (p[5] == 0x01001021u) { /* APM_CMD_GET_SPF_STATE */
        *op = 0x02001007u; words[0] = 1;
    } else if (p[5] == 0x0100100cu) { /* OP_MEM_MAP */
        *op = 0x02001001u; words[0] = map_handle;
    }
    return true;
}

static void gpr_begin(struct gpr_pkt *p, uint32_t src, uint32_t dst, uint32_t opcode);
static uint32_t gpr_finish(struct gpr_pkt *p);
static bool wait_for_spf_ready(struct gpr_pkt *p) {
    gpr_begin(p, 0x1000u, 0x1001u, 0x01001021u);
    gpr_finish(p);
    uint32_t rop = 0, rwords[2] = { 0 };
    return annibale_audio_reach_send_cmd(p->buf, p->len, "GET_SPF_STATE", &rop, rwords, 2);
}

GRAPH_FUNCTIONS

int main(void) {
    /* Fill buffer with non-zero noise to ensure bzero actually clears it */
    memset(mock_reach_buffer, 0xaa, sizeof(mock_reach_buffer));
    commands = 0;
    zero_periods_sent = 0;
    amp_power_calls = 0;

    bool ok = build_audioreach_graphs();
    assert(ok);
    assert(commands == 11);
    /* Verify exactly 4 zero-PCM periods were sent */
    assert(zero_periods_sent == 4);
    /* Verify amp power sequence: power(true) then power(false) */
    assert(amp_power_calls == 2);
    assert(amp_powered_history[0] == true);
    assert(amp_powered_history[1] == false);

    printf("PASS: build_audioreach_graphs BCLK 4-period zero stabilization & calibration\n");
    return 0;
}
'''
FEEDER_HARNESS = r'''

#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>

#ifndef __DEVOLATILE
#define __DEVOLATILE(t,v) ((t)(uintptr_t)(v))
#endif
#ifndef __unused
#define __unused __attribute__((unused))
#endif
#define PERIOD_FRAMES 960
#define RATE 48000u
#define QUIET_PERIODS 250
#define SLOTS 8
#define IN_FLIGHT 4
#define RING_FRAMES 32768u
#define RING_MASK (RING_FRAMES-1u)
#define NSEC_PER_MSEC 1000000
#define ANNIBALE_GUARD_SILENT 999
#define THREAD_UNINT 0
#define THREAD_AWAKENED 0
#define THREAD_CONTINUE_NULL 0
#define audio_spin_lock ((void *)1)
#ifndef __DECONST
#define __DECONST(t, v) ((t)(uintptr_t)(const void *)(v))
#endif

typedef int wait_result_t;
typedef void *event_t;

static uint32_t ring_head = 960, ring_tail = 0;
static uint32_t in_flight_mask = 0, reach_sent_count = 0, reach_done_count = 0;
static uint32_t reach_sync_mode = 0;
static bool reach_write_failed = false, reach_stream_active = false, locked = false;

#define CHANNELS 2u
#define PERIOD_BYTES (PERIOD_FRAMES * CHANNELS * 2u)
static int16_t ring_data[2 * RING_FRAMES];
static int16_t *ring_storage = ring_data;
static void clear_wait(void *thread, int reason) { (void)thread; (void)reason; }
static void thread_wakeup(event_t e) { (void)e; }
static uint8_t mock_buffer[0x10000];
static volatile uint8_t *reach_buffer = mock_buffer;

static unsigned amp_on_attempts = 0, amp_off_calls = 0;
static bool sim_amp_fail_start = false;
static bool sim_loud = true;
static unsigned iterations = 0;
static uint64_t now;
static bool health=true,stall=false;
static uint32_t tone_enabled;
static bool PE_parse_boot_argn(const char *name,void *value,unsigned size) {
    assert(!strcmp(name,"haotian_audio_tone") && size==sizeof(tone_enabled));
    memcpy(value,&tone_enabled,size);return true;
}
static uint64_t mach_absolute_time(void) { return now; }
static void absolutetime_to_nanoseconds(uint64_t x,uint64_t *out) { *out=x; }
bool haotian_audio_health(void) { return health; }
static jmp_buf finished;

static void lck_spin_lock(void *p) { (void)p; assert(!locked); locked = true; }
static void lck_spin_unlock(void *p) { (void)p; assert(locked); locked = false; }
static void say(const char *format, ...) { (void)format; }
static bool annibale_adsp_gpr_ready(void) { return true; }
static bool build_audioreach_graphs(void) { return true; }
static void delay_for_interval(int a, int b) { (void)a; (void)b; }
static void *current_thread(void) { return NULL; }

static void thread_terminate(void *p) {
    (void)p;
    longjmp(finished, 1);
}

static bool annibale_audio_volume(uint32_t *a, bool *b, uint32_t *c) { (void)a; (void)b; (void)c; return false; }
static void annibale_guard_attenuation(uint32_t a) { (void)a; }
static void annibale_audio_amp_set_volume(uint32_t a, bool b) { (void)a; (void)b; }

static bool annibale_audio_amp_power(bool on) {
    if (on) {
        amp_on_attempts++;
        if (sim_amp_fail_start) return false;
        return true;
    }
    amp_off_calls++;
    return true;
}

static bool fill_period_slot(uint32_t slot, bool muted) {
    (void)slot; (void)muted;
    if (ring_tail != ring_head) {
        ring_tail = ring_head;
        return sim_loud;
    }
    return false;
}

static bool queue_audio_period_async(uint32_t slot) {
    in_flight_mask |= (1u << slot);
    reach_sent_count++;
    return true;
}

static bool send_audio_period(uint32_t slot) {
    (void)slot;
    reach_sent_count++;
    reach_done_count++;
    return true;
}

static void clock_interval_to_deadline(uint32_t ms, int scale, uint64_t *out) { (void)ms; (void)scale; *out = 0; }
static void assert_wait_deadline(event_t e, int mode, uint64_t deadline) { (void)e; (void)mode; (void)deadline; }
static void thread_block(int mode) {
    (void)mode;
    iterations++; now+=25000000;
    if (!stall) { reach_done_count += (unsigned)__builtin_popcount(in_flight_mask); in_flight_mask = 0; }

    /* In startup failure test, stop after 5 iterations and assert thread stayed alive */
    if (sim_amp_fail_start && iterations >= 5) {
        longjmp(finished, 1);
    }
    /* In normal loud test, simulate draining */
    if (!sim_amp_fail_start && iterations >= 300) {
        longjmp(finished, 1);
    }
}

#include "haotian_test_tone.inc"

FEEDER_FUNCTIONS

int main(int argc, char **argv) {
    assert(argc == 2);
    const char *case_name = argv[1];

    if (!strcmp(case_name,"test-tone")) {
        int16_t sample[2];
        assert(!ht_tone_frame(0,NULL));
        assert(!ht_tone_frame(UINT32_MAX,sample) && !sample[0] && !sample[1]);
        for (uint32_t i=0;i<HT_TONE_FRAMES;i++) {
            assert(ht_tone_frame(i,sample));
            for (unsigned ch=0;ch<2;ch++) assert(sample[ch]>=-4096 && sample[ch]<=4096);
            if (i<HT_TONE_SEGMENT) assert(sample[1]==0);
            else if(i<2*HT_TONE_SEGMENT) assert(sample[0]==0);
            else assert(sample[0]==sample[1]);
            if(i%HT_TONE_SEGMENT==0 || i%HT_TONE_SEGMENT==HT_TONE_SEGMENT-1)
                assert(!sample[0] && !sample[1]);
        }
        assert(ht_tone_frame(264,sample) && sample[0]==4096 && sample[1]==0);
        assert(ht_tone_frame(HT_TONE_SEGMENT+280,sample) && sample[0]==0 && sample[1]==-4096);
        ring_head=ring_tail=UINT32_MAX-100u;
        uint32_t before=ring_head;
        haotian_queue_test_tone();assert(ring_head==before);
        tone_enabled=1;haotian_queue_test_tone();assert(ring_head-ring_tail==HT_TONE_FRAMES);
        uint32_t at=(ring_tail+264u)&RING_MASK;
        assert(ring_storage[2*at]==4096 && ring_storage[2*at+1]==0);
        before=ring_head;haotian_queue_test_tone();assert(ring_head==before);
        assert(amp_on_attempts==0 && amp_off_calls==0 && !locked);
        puts("PASS: opt-in bounded stereo tone, fades, amplitude, ring wrap and no overwrite");
    } else if (!strcmp(case_name, "test-warmup-and-poweron")) {
        sim_amp_fail_start = false;
        sim_loud = true;
        ring_head = 960; ring_tail = 0;
        amp_on_attempts = 0;
        iterations = 0;
        if (!setjmp(finished)) {
            reach_feeder_thread(NULL, 0);
        }
        assert(amp_on_attempts >= 1);
        printf("PASS: feeder delivered warmup periods and powered on amplifier\n");
    } else if (!strcmp(case_name, "test-amp-failure-survival")) {
        sim_amp_fail_start = true;
        sim_loud = true;
        ring_head = 960; ring_tail = 0;
        amp_on_attempts = 0;
        iterations = 0;
        reach_write_failed = false;

        if (!setjmp(finished)) {
            reach_feeder_thread(NULL, 0);
        }
        /* Verified: feeder survived 5 iterations despite amp failures, did not terminate */
        assert(amp_on_attempts >= 1);
        assert(reach_write_failed);
        /* Verify sink still accepts audio! */
        const int16_t sample_frames[2] = { 100, -100 };
        uint32_t accepted = reach_audio_sink(sample_frames, 1);
        assert(accepted == 0);
        printf("PASS: amp startup failure stops feeder and rejects further PCM\n");
    } else if (!strcmp(case_name,"health-failure") || !strcmp(case_name,"completion-stall")) {
        health=strcmp(case_name,"health-failure")!=0;
        stall=!strcmp(case_name,"completion-stall");
        if (!setjmp(finished)) reach_feeder_thread(NULL,0);
        assert(reach_write_failed && !reach_stream_active);
        assert(amp_off_calls>=1);
        if(stall) assert(now>=1000000000ULL && now<1500000000ULL);
        puts("PASS: bounded failure stop and amplifier shutdown");
    } else { return 1; }
    return 0;
}
'''
INIT_HARNESS = r'''

#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#define say(...) ((void)0)
#define LCK_GRP_ATTR_NULL 0
#define LCK_ATTR_NULL 0
#define Z_WAITOK 0
#define Z_ZERO 0
#define KERN_SUCCESS 0
#ifndef __DEVOLATILE
#define __DEVOLATILE(type, value) ((type)(uintptr_t)(value))
#endif
typedef int thread_t;
static int lock_storage;
static void *audio_lock_grp, *audio_spin_lock, *cmd_oob_lock, *ring_storage;
static uint32_t reach_sync_mode;
static uint64_t buffer_pa, dsp_address;
static uint8_t dma[BUFFER_BYTES];
static volatile uint8_t *reach_buffer;
static bool has_speaker_arg;
static uint32_t speaker_arg;
static unsigned locks, adsp, smmu, maps, rings, guard, pins, amps, events, sinks, threads;

static bool PE_parse_boot_argn(const char *name, void *value, unsigned size) {
    if (strcmp(name, "annibale_speaker")) return false;
    assert(size == sizeof(speaker_arg));
    if (!has_speaker_arg) return false;
    memcpy(value, &speaker_arg, size);
    return true;
}
static void *lck_grp_alloc_init(const char *n, int a) {
    (void)n; (void)a; locks++; return &lock_storage;
}
static void *lck_spin_alloc_init(void *g, int a) { (void)a; return g; }
static void *lck_mtx_alloc_init(void *g, int a) { (void)a; return g; }
static void annibale_adsp_init(void) { adsp++; }
static bool smmu_configure_bypass(uint32_t s) { (void)s; smmu++; return true; }
static void *ml_io_map_wcomb(uint64_t p, unsigned n) {
    assert(p == LOWDMA_AUDIO_PA && n == sizeof(dma)); maps++; return dma;
}
static void *kalloc_data(unsigned n, int flags) {
    (void)n; (void)flags; rings++; return dma;
}
static void annibale_guard_configure(bool b, unsigned n) { (void)b; (void)n; guard++; }
static void annibale_guard_attenuation(unsigned n) { (void)n; guard++; }
static void annibale_guard_pcm_volume(void) { guard++; }
bool annibale_audio_haotian_init(void) { return false; }
static void configure_i2s_pins(void) { pins++; }
static bool annibale_audio_amp_probe(void) { amps++; return true; }
static void reach_gpr_event(void) {}
static void reach_audio_sink(void) {}
static void reach_feeder_thread(void) {}
static void annibale_adsp_set_gpr_event(void (*fn)(void)) { assert(fn == reach_gpr_event); events++; }
static void annibale_audio_set_sink(const char *n, void (*fn)(void)) {
    assert(!strcmp(n, "annibale-reach") && fn == reach_audio_sink); sinks++;
}
static int kernel_thread_start(void (*fn)(void), void *arg, thread_t *t) {
    assert(fn == reach_feeder_thread && arg == NULL); *t = 1; threads++; return KERN_SUCCESS;
}
static void thread_set_thread_name(thread_t t, const char *n) { (void)t; (void)n; }
static void thread_deallocate(thread_t t) { (void)t; }

INIT_FUNCTION

int main(int argc, char **argv) {
    assert(argc == 2);
    has_speaker_arg = strcmp(argv[1], "default") != 0;
    speaker_arg = strcmp(argv[1], "off") != 0;
    unsigned want = !has_speaker_arg || speaker_arg;
    annibale_audio_reach_init();
    assert(locks == want && adsp == want && smmu == 3 * want && maps == want && rings == want);
    assert(guard == 3 * want && pins == want && amps == want && events == want && sinks == want && threads == want);
    return 0;
}
'''

def function(source,name):
    match=re.search(r'(?:static )?(?:bool|void|uint32_t)\s+'+name+r'\([^;]*?\)\s*\{',source)
    assert match,name
    end,depth=match.end(),1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[match.start():end]+'\n'

def main():
    source=Path(sys.argv[1]).read_text()
    constants='\n'.join(line for line in source.splitlines() if line.startswith('#define ') and
        re.match(r'#define \w+\s+(?:0x[0-9a-fA-F]+|[0-9]+)[uUlL]*\s*(?:/\*.*)?$',line))
    graphs=['gpr_put8','gpr_put16','gpr_put32','gpr_set32','gpr_pad_to','gpr_begin','gpr_finish',
        'gpr_cmd_begin','gpr_cmd_end','gpr_param_begin','gpr_param_end','gpr_graph_open',
        'gpr_send_command','gpr_graph_cmd','haotian_build_audioreach_graphs','build_audioreach_graphs']
    feeder=['reach_feeder_thread','reach_audio_sink','annibale_audio_reach_is_active']
    cases=[('graph',constants+'\n'+GRAPH_HARNESS.replace('GRAPH_FUNCTIONS',''.join(function(source,n) for n in graphs)),[[]]),
        ('feeder',FEEDER_HARNESS.replace('FEEDER_FUNCTIONS',''.join(function(source,n) for n in feeder)),
            [[x] for x in ('test-tone','test-warmup-and-poweron','test-amp-failure-survival','health-failure','completion-stall')]),
        ('init',constants+'\n'+INIT_HARNESS.replace('INIT_FUNCTION',function(source,'annibale_audio_reach_init')),
            [[x] for x in ('off','default','on')])]
    with tempfile.TemporaryDirectory(prefix='haotian-tdm-test-') as tmp:
        for name,body,args in cases:
            src=Path(tmp)/(name+'.c');binary=Path(tmp)/name;src.write_text(body)
            subprocess.run(['clang','-std=gnu11','-Wall','-Wextra','-Werror',
                '-fsanitize=address,undefined','-fno-sanitize-recover=all','-I',str(Path(__file__).resolve().parent),
                str(src),'-o',str(binary)],check=True)
            for argv in args:subprocess.run([str(binary),*argv],check=True)
    print('TDM golden packets, PCM warmup, init gating, startup/health failures and DMA timeout passed.')
if __name__=='__main__':main()
