/* SPDX-License-Identifier: GPL-2.0-only
 * Protected haotian path. Sequences follow MiCode CS35L43 d2ddef03.
 */
#include <kern/kalloc.h>
#include "haotian_halo.h"

/* Populated locally after cloud compilation; volatile prevents constant folding. */
static const volatile uint8_t haotian_fw_slot[HH_CAPACITY]
    __attribute__((used,section("__DATA,__cs35fw"))) = "HCS35SLOTv1";
static LCK_GRP_DECLARE(haotian_play_group,"haotian-speaker");
static LCK_MTX_DECLARE(haotian_play_lock,&haotian_play_group);
static uint8_t *haotian_fw_copy;
static struct hh_bundle haotian_bundle;
static struct hh_device haotian_halo[2]; /* T, B: factory calibration order. */
static uint8_t haotian_addresses[2]={0x42,0x40};
static bool haotian_play_ready,haotian_play_failed,haotian_play_powered;
static bool haotian_play_verify_program;
/* Match the feeder's initial desired volume even before its first volume ioctl.
 * Hardware stays muted during preparation and the zero-PCM warmup. */
static bool haotian_play_muted=false;
static uint64_t haotian_health_time;
static uint32_t haotian_heartbeat[2],haotian_stagnant[2];
static uint32_t haotian_diagnostic_enabled,haotian_diagnostic_ticks,haotian_diagnostic_count;
static uint32_t haotian_input_poll_count;
static uint64_t haotian_input_poll_started;
static uint32_t haotian_input_t,haotian_input_b;
static uint32_t haotian_input_peak[2];
static bool haotian_input_ok;

/* Resolve optional read-only diagnostics from validated WMFW metadata and the
 * live algorithm table. Never guess firmware addresses or write these controls. */
static bool haotian_diagnostic_control(struct hh_device *d,const char *wanted,uint32_t *address) {
    struct hh_image f=haotian_bundle.image[0];
    for (uint32_t at=40;at<f.size;) {
        const uint8_t *region=f.data+at;uint32_t n=hh_le32(region+4);
        if (n>f.size-at-8) return false;
        if (region[3]==0xf2) {
            const uint8_t *p=region+8;uint32_t cursor=4;
            if (n<4 || !hh_string(p,n,&cursor,1,NULL,NULL) ||
                !hh_string(p,n,&cursor,2,NULL,NULL) || cursor>n || n-cursor<4) return false;
            uint32_t id=hh_le32(p),count=hh_le32(p+cursor);cursor+=4;
            for (uint32_t c=0;c<count;c++) {
                if (cursor>n || n-cursor<8) return false;
                uint32_t offset=hh_le16(p+cursor),type=hh_le16(p+cursor+2),size=hh_le32(p+cursor+4);
                cursor+=8;
                if (size>n-cursor) return false;
                const uint8_t *body=p+cursor,*name;uint32_t b=0,len=0;
                if (!hh_string(body,size,&b,1,&name,&len) ||
                    !hh_string(body,size,&b,1,NULL,NULL) || !hh_string(body,size,&b,2,NULL,NULL) ||
                    b>size || size-b<8) return false;
                if (type==5 && hh_le32(body+b+4)==4 && len==strlen(wanted) && !memcmp(name,wanted,len)) {
                    for (uint32_t i=0;i<d->count;i++)
                        if (d->alg[i].id==id && offset<d->alg[i].xs) {
                            *address=0x2800000+4*(d->alg[i].xb+offset);return true;
                        }
                    return false;
                }
                cursor+=size;
            }
        }
        at+=8+n;
    }
    return false;
}

static void haotian_play_diagnostic(void) {
    uint64_t elapsed=0;
    absolutetime_to_nanoseconds(mach_absolute_time()-haotian_input_poll_started,&elapsed);
    printf("haudio: playback diagnostic #%u t_ms=%llu\n",haotian_diagnostic_count,
        (unsigned long long)(elapsed/1000000ULL));
    const uint32_t regs[]={0x2014,0x2018,0x2c04,0x2d10,0x4800,0x4804,0x4808,
        0x4820,0x4840,0x4c00,0x4c40,0x4c44,0x6000,0x6808,0x6c04,
        0x10014,0x10090,0x10094,0x10098};
    /* CLOCK_OK only establishes the clock path. Input/stream/PM and protection
     * telemetry is needed to distinguish silent ASP data from downstream loss.
     * These are optional, read-only scalar controls resolved from this image. */
    const char *const controls[]={"AUDIO_EN_STATUS","CLOCK_OK","ERROR","LAST_CMD","ABNORMAL_MUTE",
        "AUDIO_IN_MAX","INVALID_STRM_CNT","ACT_BOOT_CNT","PM_CUR_STATE","PCL_GAIN_MIN","EXCUR_GAIN_MAX"};
    for (unsigned i=0;i<2;i++) {
        struct hh_device *d=&haotian_halo[i];
        for (unsigned r=0;r<sizeof(regs)/sizeof(regs[0]);r++) {
            uint32_t value=0;bool ok=d->read(d->context,regs[r],&value);
            printf("haudio: %c playback diagnostic reg=%#x value=%#x read=%u\n",i?'B':'T',regs[r],value,ok);
        }
        for (unsigned c=0;c<sizeof(controls)/sizeof(controls[0]);c++) {
            uint32_t address=0,value=0;bool found=haotian_diagnostic_control(d,controls[c],&address);
            bool ok=found && d->read(d->context,address,&value);
            printf("haudio: %c playback diagnostic %s reg=%#x value=%#x found=%u read=%u\n",
                i?'B':'T',controls[c],address,value,found,ok);
        }
    }
}

/* Read only the protection input peak once per health poll. Full snapshots
 * take long enough that the 0.6 s tone can pass between them; this keeps a
 * 100 ms timeline of both channels without touching any writable control. */
static void haotian_play_input_poll(void) {
    static uint32_t address[2],resolved;
    uint32_t value[2]={UINT32_MAX,UINT32_MAX};
    if (!resolved) {
        bool a=haotian_diagnostic_control(&haotian_halo[0],"AUDIO_IN_MAX",&address[0]);
        bool b=haotian_diagnostic_control(&haotian_halo[1],"AUDIO_IN_MAX",&address[1]);
        resolved=(a&&b)?2u:1u;
    }
    bool ok=resolved==2u;
    for (unsigned i=0;i<2;i++) if (ok) {
        if (!haotian_halo[i].read(haotian_halo[i].context,address[i],&value[i])) {
            value[i]=UINT32_MAX;ok=false;
        }
    }
    if (!haotian_input_ok && ok) {
        haotian_input_t=value[0];haotian_input_b=value[1];
        haotian_input_peak[0]=haotian_input_peak[1]=0;
        haotian_input_ok=true;
    }
    if (ok) {
        if (value[0]!=UINT32_MAX && value[0]>haotian_input_t) haotian_input_t=value[0];
        if (value[1]!=UINT32_MAX && value[1]>haotian_input_b) haotian_input_b=value[1];
        if (value[0]!=UINT32_MAX && value[0]>haotian_input_peak[0]) haotian_input_peak[0]=value[0];
        if (value[1]!=UINT32_MAX && value[1]>haotian_input_peak[1]) haotian_input_peak[1]=value[1];
    }
    uint64_t elapsed=0;
    absolutetime_to_nanoseconds(mach_absolute_time()-haotian_input_poll_started,&elapsed);
    printf("haudio: input poll #%u t_ms=%llu T=%d/%u B=%d/%u ok=%u\n",haotian_input_poll_count,
        (unsigned long long)(elapsed/1000000ULL),
        value[0]==UINT32_MAX?-1:(int)value[0],haotian_input_peak[0],
        value[1]==UINT32_MAX?-1:(int)value[1],haotian_input_peak[1],ok?1u:0u);
    haotian_input_poll_count++;
}

static bool haotian_halo_read(void *context,uint32_t reg,uint32_t *value) {
    uint8_t a[4]={(uint8_t)(reg>>24),(uint8_t)(reg>>16),(uint8_t)(reg>>8),(uint8_t)reg},r[4];
    if (!haotian_amp_identity_xfer(*(uint8_t *)context,a,4,r,4)) {
        printf("haudio: I2C read failed addr=%#x reg=%#x\n",*(uint8_t *)context,reg);return false;
    }
    *value=hh_be32(r);return true;
}
static bool haotian_halo_write(void *context,uint32_t reg,const uint8_t *data,uint32_t size) {
    if (!data || !size || (size&3) || (reg&3) || size>0x10000 || reg>UINT32_MAX-size) return false;
    while (size) {
        uint32_t n=size>128?128:size;
        uint8_t p[132]={(uint8_t)(reg>>24),(uint8_t)(reg>>16),(uint8_t)(reg>>8),(uint8_t)reg};
        memcpy(p+4,data,n);
        if (!haotian_amp_identity_xfer(*(uint8_t *)context,p,n+4,NULL,0)) {
            printf("haudio: I2C write failed addr=%#x reg=%#x bytes=%u\n",*(uint8_t *)context,reg,n);return false;
        }
        reg+=n;data+=n;size-=n;
    }
    return true;
}
static void haotian_play_reset(bool release) {
    lck_mtx_lock(amp_lock);
    if (gpio_map_locked()) {
        gpio_push_pull(107,release);gpio_push_pull(108,release);
        if (!release) gpio_push_pull(67,false);
    }
    lck_mtx_unlock(amp_lock);
    delay_for_interval(2,NSEC_PER_MSEC);
}
/* Capture the HALO bus-error registers before reset destroys the evidence.
 * Register layout follows wm_halo_bus_error in the stock wm_adsp driver. */
static void haotian_halo_fault_info(struct hh_device *d,unsigned index) {
    const uint32_t regs[]={0x10010,0x10018,0x2800fa8,0x280105c,0x2800fac,
        0x25e2040,0x25e2044,0x2bc3100,0x2bc3104,0x2bc3108,0x2bc310c,
        0x2bc3110,0x2bc3114};
    for (unsigned i=0;i<sizeof(regs)/sizeof(regs[0]);i++) {
        uint32_t value=0;
        bool ok=d->read(d->context,regs[i],&value);
        printf("haudio: %c fault register=%#x value=%#x transport=%u\n",
            index?'B':'T',regs[i],value,ok);
    }
}
/* I2C may itself have failed: hardware reset is the final shutdown mechanism. */
static void haotian_play_fault(const char *where) {
    haotian_play_failed=true;haotian_play_ready=false;haotian_play_powered=false;
    haotian_play_reset(false);
    printf("haudio: protection stop (%s); both amplifiers held in reset\n",where);
}
static bool haotian_halo_poll(struct hh_device *d,uint32_t reg,uint32_t mask,uint32_t expected,unsigned tries) {
    uint32_t value=0;
    for (unsigned i=0;i<tries;i++) {
        if (!d->read(d->context,reg,&value)) return false;
        if ((value&mask)==expected) return true;
        delay_for_interval(2,NSEC_PER_MSEC);
    }
    printf("haudio: poll timeout addr=%#x reg=%#x value=%#x mask=%#x expected=%#x\n",
        *(uint8_t *)d->context,reg,value,mask,expected);
    return false;
}
static bool haotian_halo_mpu(struct hh_device *d) {
    if (!hh_write32(d,0x2bc3140,0x5555) || !hh_write32(d,0x2bc3140,0xaaaa)) return false;
    const uint32_t fields[]={0,4,8,12,20};
    bool ok=true;
    for (unsigned bank=0;bank<4 && ok;bank++)
        for (unsigned f=0;f<5 && ok;f++) ok=hh_write32(d,0x2bc3000+bank*24+fields[f],~0u);
    bool locked=hh_write32(d,0x2bc3140,0);
    if (!ok || !locked) return false;
    for (unsigned bank=0;bank<4;bank++) {
        uint32_t values[5];
        for (unsigned f=0;f<5;f++)
            if (!d->read(d->context,0x2bc3000+bank*24+fields[f],&values[f])) return false;
        printf("haudio: MPU addr=%#x bank=%u xm=%#x ym=%#x window=%#x xr=%#x yr=%#x\n",
            *(uint8_t *)d->context,bank,values[0],values[1],values[2],values[3],values[4]);
    }
    return true;
}
static bool haotian_halo_patch(struct hh_device *d,bool up) {
    bool ok=hh_write32(d,0x40,0x55) && hh_write32(d,0x40,0xaa) && hh_write32(d,0x2084,up?0xf1aa0:0xf1aa3);
    bool a=hh_write32(d,0x40,0xcc),b=hh_write32(d,0x40,0x33);
    return ok && a && b;
}
static bool haotian_halo_volume(struct hh_device *d,bool audible) {
    /* Stock tinymix on this device reports 817 for Digital PCM Volume.
     * Preserve that proven hardware code; zero is its mute setting. The
     * software guard additionally imposes at least 18dB attenuation. */
    return hh_update(d,0x6000,0x3fff,((audible?817u:0u)<<3)|3u);
}
/* Seven message slots (indices 1..7); slot zero is reserved. Read a bounded
 * snapshot and advance QUEUE_RD so firmware notifications cannot fill the ring.
 * Error, memory-validation and watchdog messages latch the output off. */
static bool haotian_halo_mailbox(struct hh_device *d) {
    uint32_t wp,rp;
    if (!d->read(d->context,d->ctl[HH_QUEUE_WT].address,&wp) ||
        !d->read(d->context,d->ctl[HH_QUEUE_RD].address,&rp)) return false;
    if (wp<0x13004 || wp>0x1301c || rp<0x13004 || rp>0x1301c || (wp&3) || (rp&3)) return false;
    uint32_t index=(rp&0x1f)/4,end=(wp&0x1f)/4;
    for (unsigned count=0;index!=end && count<7;count++) {
        uint32_t message;
        if (!d->read(d->context,0x13000+4*index,&message)) return false;
        uint32_t type=message>>24;
        if (type!=2 && type!=0xa && type!=0xb && type!=0xd) {
            printf("haudio: DSP mailbox protection event %#x\n",message);return false;
        }
        if (++index==8) index=1;
    }
    if (index!=end) return false;
    return hh_write32(d,d->ctl[HH_QUEUE_RD].address,wp) && hh_write32(d,0x10010,0x80000000);
}
/* Check actual PM words before executing them. Algorithm-table readback covers
 * X memory, but cannot detect a dropped/corrupted program-memory transfer. */
static bool haotian_halo_verify_program(struct hh_device *d,struct hh_image f,unsigned index) {
    unsigned words=0;
    for (uint32_t at=40;at<f.size;) {
        const uint8_t *p=f.data+at;
        uint32_t type=p[3],n=hh_le32(p+4),address;
        if (type==16) {
            if (!hh_memory(type,hh_le32(p)&0xffffff,n,&address)) return false;
            for (uint32_t off=0;off<n;off+=4) {
                uint32_t actual=0,expected=hh_be32(p+8+off);
                if (!d->read(d->context,address+off,&actual) || actual!=expected) {
                    printf("haudio: %c program readback failed reg=%#x expected=%#x actual=%#x\n",
                        index?'B':'T',address+off,expected,actual);return false;
                }
                words++;
            }
        }
        at+=8+n;
    }
    printf("haudio: %c program readback verified %u words\n",index?'B':'T',words);
    return words!=0;
}
static bool haotian_halo_checkpoint(struct hh_device *d,unsigned index,const char *stage) {
    uint32_t irq=0,core=0;
    bool ok=d->read(d->context,0x10018,&irq) && d->read(d->context,0x2bc1000,&core);
    printf("haudio: %c HALO checkpoint %s irq3=%#x core=%#x transport=%u\n",
        index?'B':'T',stage,irq,core,ok);
    return ok;
}
/* Stock cs35l43.c maps the user-facing PCM Source "DSP" to DSP_TX5 (0x36),
 * not DSP_TX1 (0x32). Confirmed on both amps in three Android playback snapshots.
 * Keep this behind the HALO firmware/calibration checks; never route raw ASP to DAC. */
static bool haotian_halo_configure_serial(struct hh_device *d,unsigned index) {
    return hh_update(d,0x2c0c,0x1f,3) && hh_write32(d,0x4808,0x20200000) &&
        hh_update(d,0x4840,0x3f,32) && hh_write32(d,0x4820,index?0x401:0x200) &&
        hh_write32(d,0x4c40,8) && hh_write32(d,0x4c44,8) &&
        hh_write32(d,0x4c00,0x36) && hh_write32(d,0x4800,0x10000) &&
        hh_update(d,0x2018,0x3731,0x3720) &&
        hh_update(d,0x2c04,0x800,0x800) && hh_update(d,0x2c04,0x7e0,0x28<<5) &&
        hh_update(d,0x2c04,0x10,0) && hh_update(d,0x2c04,7,0) &&
        hh_update(d,0x2c04,0x800,0) && hh_update(d,0x2c04,0x10,0x10) &&
        hh_write32(d,0x2d10,18|(33<<12));
}
static bool haotian_halo_prepare(struct hh_device *d,unsigned index) {
    uint32_t id,rev;
    if (!d->read(d->context,0,&id) || !d->read(d->context,4,&rev) || id!=0x35a42 || rev!=0xa1) return false;
    printf("haudio: %c CS35L43 identity=%#x/%#x; loading protection firmware\n",index?'B':'T',id,rev);
    if (!hh_write32(d,0x2014,0) || !hh_update(d,0x2018,1,0) || !haotian_halo_volume(d,false) ||
        !hh_update(d,0x2bc1000,1,0) || !hh_update(d,0x2b80010,1,1) ||
        /* Explicit cold-load values from cs35l43_dsp_reset in the stock driver.
         * Do not rely on the bootloader leaving 0x80 set: readback was zero. */
        !hh_write32(d,0x2bc1000,0x80) ||
        !hh_write32(d,0x7404,0x11330000) || !hh_write32(d,0x3850,0x50000802) ||
        !hh_write32(d,0x10110,~0u) || !hh_write32(d,0x10114,~0u) || !hh_write32(d,0x10118,~0u) ||
        !hh_update(d,0x7424,0x7f,3) || !hh_update(d,0x3808,0x7f,0x40) ||
        !hh_update(d,0x6404,0xffffff,0x5604) || !hh_update(d,0x201c,0x1010,0x1010) ||
        !hh_update(d,0x480c,3,3) || !hh_update(d,0x6c04,0x3e0,18u<<5) ||
        !hh_update(d,0x6808,0x3fff,16245) ||
        !hh_write32(d,0x4c48,0x29) || !hh_write32(d,0x4c4c,0x19) ||
        !hh_write32(d,0x4c50,0x18) || !hh_write32(d,0x4c54,0x28)) return false;
    if (!hh_load_fw(d,haotian_bundle.image[0]) ||
        (haotian_play_verify_program && !haotian_halo_verify_program(d,haotian_bundle.image[0],index)) ||
        !hh_algorithms(d) ||
        !hh_load_coefficients(d,haotian_bundle.image[index+1]) ||
        !hh_write32(d,d->ctl[HH_CAL_EN].address,0) || !hh_write32(d,d->ctl[HH_AMBIENT].address,30) ||
        !hh_write32(d,d->ctl[HH_ACT_BOOT].address,1) || !hh_write32(d,0x2900,2) ||
        !haotian_halo_mpu(d) || !haotian_halo_checkpoint(d,index,"before start") ||
        !hh_write32(d,0x2bc1000,0x281) ||
        !haotian_halo_poll(d,d->ctl[HH_HALO_STATE].address,~0u,2,100) ||
        !haotian_halo_checkpoint(d,index,"after start") || !hh_write32(d,0x13020,0x02000003) ||
        !hh_load_coefficients(d,haotian_bundle.image[index+3]) ||
        !hh_write32(d,d->ctl[HH_CAL_R].address,haotian_bundle.cal[index]) ||
        !hh_write32(d,d->ctl[HH_CAL_EN].address,0) ||
        !haotian_halo_checkpoint(d,index,"after tuning")) return false;
    uint32_t cal,mode;
    if (!d->read(d->context,d->ctl[HH_CAL_R].address,&cal) || cal!=haotian_bundle.cal[index] ||
        !d->read(d->context,d->ctl[HH_CAL_EN].address,&mode) || mode!=0 ||
        !haotian_halo_mailbox(d)) return false;
    if (!haotian_halo_configure_serial(d,index) ||
        !haotian_halo_checkpoint(d,index,"after serial clock")) return false;
    printf("haudio: %c HALO ready, calibration verified; TDM slot %u, output muted\n",index?'B':'T',index);
    return true;
}
static bool haotian_play_init(void) {
    lck_mtx_lock(&haotian_play_lock);
    if (haotian_play_ready || haotian_play_failed) {
        bool ready=haotian_play_ready;lck_mtx_unlock(&haotian_play_lock);return ready;
    }
    haotian_fw_copy=kalloc_data(HH_CAPACITY,Z_WAITOK);
    if (!haotian_fw_copy) { haotian_play_failed=true;goto done; }
    for (unsigned i=0;i<HH_CAPACITY;i++) haotian_fw_copy[i]=haotian_fw_slot[i];
    if (!hh_bundle_open(haotian_fw_copy,HH_CAPACITY,&haotian_bundle)) {
        printf("haudio: missing or invalid local firmware/calibration bundle; no hardware accessed\n");
        haotian_play_failed=true;goto done;
    }
    /* Full physical PM readback is a slow, explicit bring-up diagnostic.
     * Bundle CRCs, firmware validation, bus ACK/error checks, runtime identity,
     * calibration readback and all live protection checks remain mandatory. */
    uint32_t verify_program=0;
    (void)PE_parse_boot_argn("haotian_audio_pm_verify",&verify_program,sizeof(verify_program));
    haotian_play_verify_program=verify_program!=0;
    (void)PE_parse_boot_argn("haotian_audio_diag",&haotian_diagnostic_enabled,sizeof(haotian_diagnostic_enabled));
    printf("haudio: validated local bundle; full PM readback=%u\n",haotian_play_verify_program);
    for (unsigned i=0;i<2;i++) {
        haotian_halo[i].context=&haotian_addresses[i];
        haotian_halo[i].read=haotian_halo_read;haotian_halo[i].write=haotian_halo_write;
        if (!hh_validate_fw(&haotian_halo[i],haotian_bundle.image[0])) {
            haotian_play_failed=true;goto done;
        }
    }
    lck_mtx_lock(amp_lock);
    bool mapped=gpio_map_locked();lck_mtx_unlock(amp_lock);
    if (!mapped) { haotian_play_failed=true;goto done; }
    haotian_play_reset(false);haotian_play_reset(true);
    for (unsigned i=0;i<2;i++) if (!haotian_halo_prepare(&haotian_halo[i],i)) {
        haotian_play_fault("firmware/amp initialization");goto done;
    }
    haotian_play_ready=true;
done:
    if (!haotian_play_ready && haotian_fw_copy) {
        kfree_data(haotian_fw_copy,HH_CAPACITY);haotian_fw_copy=NULL;
    }
    bool ready=haotian_play_ready;lck_mtx_unlock(&haotian_play_lock);return ready;
}
static bool haotian_play_probe(void) {
    lck_mtx_lock(&haotian_play_lock);
    bool ready=haotian_play_ready && !haotian_play_failed;
    lck_mtx_unlock(&haotian_play_lock);return ready;
}
static bool haotian_play_power(bool on) {
    lck_mtx_lock(&haotian_play_lock);
    bool ok=haotian_play_ready && !haotian_play_failed;
    if (!ok) { lck_mtx_unlock(&haotian_play_lock);return !on; }
    if (on==haotian_play_powered) { lck_mtx_unlock(&haotian_play_lock);return true; }
    const char *phase="preflight";unsigned channel=0;
    for (unsigned i=0;i<2 && ok;i++) {
        channel=i;
        struct hh_device *d=&haotian_halo[i];
        if (on) {
            phase="preflight";
            uint32_t status=0,irq1=0,irq3=0;
            /* Clear only the PDN event, never faults. Faults are latched until reboot. */
            ok=d->read(d->context,0x10010,&irq1) && d->read(d->context,0x10018,&irq3);
            printf("haudio: %c power preflight irq1=%#x irq3=%#x transport=%u\n",i?'B':'T',irq1,irq3,ok);
            ok=ok && !(irq1&0x1c700000) && !(irq3&0x400c1);
            if (!ok) break;
            phase="HALO ready";
            ok=haotian_halo_poll(d,d->ctl[HH_HALO_STATE].address,~0u,2,10);
            if (!ok) break;
            phase="hardware enable";
            ok=
                hh_write32(d,0x10010,0x10000) && haotian_halo_patch(d,true) &&
                hh_write32(d,0x2014,1) && hh_update(d,0x2018,1,1) &&
                hh_write32(d,0x13020,0x0b000001);
            if (!ok) break;
            bool running=false;
            phase="DSP audio state";
            for (unsigned tries=0;ok && tries<50;tries++) {
                ok=d->read(d->context,d->ctl[HH_AUDIO_STATE].address,&status);
                if (ok && (status==1 || status==2 || status==7)) { running=true;break; }
                if (ok && status>=3 && status<=5) { ok=false;break; }
                delay_for_interval(2,NSEC_PER_MSEC);
            }
            printf("haudio: %c AUDIO_PLAY state=%#x transport=%u accepted=%u\n",i?'B':'T',status,ok,running);
            ok=ok && running;
            if (!ok) break;
            phase="mailbox acknowledgement";ok=haotian_halo_mailbox(d);
            if (!ok) break;
            phase="output volume";ok=haotian_halo_volume(d,!haotian_play_muted);
        } else {
            phase="pause and power down";
            ok=haotian_halo_volume(d,false) && hh_write32(d,0x13020,0x0b000002);
            if (ok) delay_for_interval(5,NSEC_PER_MSEC);
            ok=ok && haotian_halo_mailbox(d) && hh_update(d,0x2018,1,0) && haotian_halo_patch(d,false);
            if (ok) delay_for_interval(1,NSEC_PER_MSEC);
            ok=ok && hh_write32(d,0x2014,0) && haotian_halo_poll(d,0x10010,0x10000,0x10000,50);
        }
    }
    if (ok) {
        lck_mtx_lock(amp_lock);gpio_push_pull(67,on);lck_mtx_unlock(amp_lock);
        haotian_play_powered=on;
        haotian_diagnostic_ticks=0;
        haotian_input_poll_count=0;
        haotian_input_t=haotian_input_b=0;
        haotian_input_peak[0]=haotian_input_peak[1]=0;
        haotian_input_ok=false;
        if (on) haotian_input_poll_started=mach_absolute_time();
        printf("haudio: dual protected amplifiers %s\n",on?"playing":"standby");
    } else {
        printf("haudio: %c power transition failed on=%u phase=%s\n",channel?'B':'T',on,phase);
        /* Preflight has not enabled either output, so preserve its diagnostics.
         * Failures after enabling hardware go straight to reset. */
        if (on && channel==0 && !strcmp(phase,"preflight"))
            for (unsigned i=0;i<2;i++) haotian_halo_fault_info(&haotian_halo[i],i);
        haotian_play_fault(on?"power on":"power off");
    }
    lck_mtx_unlock(&haotian_play_lock);return ok;
}
static void haotian_play_volume(uint32_t below,bool muted) {
    (void)below;
    lck_mtx_lock(&haotian_play_lock);haotian_play_muted=muted;
    if (haotian_play_ready && haotian_play_powered) {
        for (unsigned i=0;i<2;i++) if (!haotian_halo_volume(&haotian_halo[i],!muted)) {
            haotian_play_fault("volume update");break;
        }
    }
    lck_mtx_unlock(&haotian_play_lock);
}
bool haotian_audio_health(void) {
    lck_mtx_lock(&haotian_play_lock);
    bool ok=haotian_play_ready && !haotian_play_failed;
    uint64_t now=mach_absolute_time(),ns=0;
    absolutetime_to_nanoseconds(now-haotian_health_time,&ns);
    if (ok && ns>=100000000ULL) {
        haotian_health_time=now;
        for (unsigned i=0;i<2 && ok;i++) {
            struct hh_device *d=&haotian_halo[i];uint32_t irq,err,halo,audio,heartbeat;
            ok=d->read(d->context,0x10010,&irq) && !(irq&0x1c700000) &&
                d->read(d->context,0x10018,&err) && !(err&0x400c1) &&
                d->read(d->context,d->ctl[HH_HALO_STATE].address,&halo) && halo==2 &&
                d->read(d->context,d->ctl[HH_AUDIO_STATE].address,&audio) &&
                (haotian_play_powered?(audio==1 || audio==2 || audio==6 || audio==7):audio==0) &&
                haotian_halo_mailbox(d) && d->read(d->context,d->ctl[HH_HEARTBEAT].address,&heartbeat);
            if (ok) {
                if (haotian_play_powered && heartbeat==haotian_heartbeat[i]) haotian_stagnant[i]++;
                else haotian_stagnant[i]=0;
                haotian_heartbeat[i]=heartbeat;
                if (haotian_stagnant[i]>=3) ok=false;
            }
        }
        if (!ok) haotian_play_fault("fault monitor");
        /* Capture the first healthy playback window, including short tones.
         * Then space the remaining snapshots by three health polls. Reset the
         * interval: an equality-only tick counter otherwise logs just once. */
        if (ok && haotian_play_powered && haotian_diagnostic_enabled &&
            haotian_input_poll_count<12) {
            haotian_play_input_poll();
            if (ok && haotian_diagnostic_count<4 &&
                (haotian_diagnostic_count==0 || ++haotian_diagnostic_ticks>=3)) {
                haotian_diagnostic_ticks=0;
                haotian_diagnostic_count++;haotian_play_diagnostic();
            }
        }
    }
    lck_mtx_unlock(&haotian_play_lock);return ok;
}
