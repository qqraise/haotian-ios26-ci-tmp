/* Runs the production loader against a model of HALO packed/unpacked memory. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "haotian_halo.h"

static uint8_t xp[24576],yp[6144];
static uint32_t xm[8192],ym[2048],writes,fail_at;
static void decode(uint8_t *packed,uint32_t *words,unsigned count) {
    for (unsigned i=0;i<count;i++) words[i]=(uint32_t)packed[(3*i)^3] |
        (uint32_t)packed[(3*i+1)^3]<<8 | (uint32_t)packed[(3*i+2)^3]<<16;
}
static bool read_memory(void *context,uint32_t address,uint32_t *out) {
    (void)context;
    if (address>=0x2800000 && address<0x2808000) { *out=xm[(address-0x2800000)/4];return true; }
    if (address>=0x3400000 && address<0x3402000) { *out=ym[(address-0x3400000)/4];return true; }
    return false;
}
static bool write_memory(void *context,uint32_t address,const uint8_t *p,uint32_t n) {
    (void)context;writes++;
    if (fail_at && writes==fail_at) return false;
    assert(n && !(n&3) && !(address&3));
    if (address>=0x3800000 && address+n<=0x3804fec) return true;
    uint8_t *packed;uint32_t *words,base,unpacked;unsigned count;
    if ((address>=0x2000000 && address<0x2006000) || (address>=0x2800000 && address<0x2808000)) {
        packed=xp;words=xm;base=0x2000000;unpacked=0x2800000;count=8192;
    } else {
        packed=yp;words=ym;base=0x2c00000;unpacked=0x3400000;count=2048;
    }
    if (address<unpacked) {
        assert(address>=base && address-base+n<=count*3);
        memcpy(packed+address-base,p,n);decode(packed,words,count);
    } else {
        assert(address-unpacked+n<=count*4);
        unsigned start=(address-unpacked)/4;
        for (unsigned i=0;i<n/4;i++) {
            uint32_t value=hh_be32(p+4*i);words[start+i]=value;
            for (unsigned j=0;j<3;j++) packed[((start+i)*3+j)^3]=(uint8_t)(value>>(8*j));
        }
    }
    return true;
}
static struct hh_device device(void) {
    struct hh_device d={0};d.read=read_memory;d.write=write_memory;return d;
}
int main(int argc,char **argv) {
    assert(argc==2);
    FILE *f=fopen(argv[1],"rb");assert(f);
    uint8_t *data=calloc(1,HH_CAPACITY);assert(data);
    size_t count=fread(data,1,HH_CAPACITY,f);assert(count==HH_CAPACITY);fclose(f);
    struct hh_bundle b;assert(hh_bundle_open(data,HH_CAPACITY,&b));
    assert(b.cal[0]>=2793 && b.cal[1]>=2793);
    struct hh_device d=device();
    assert(hh_load_fw(&d,b.image[0]));
    assert(hh_algorithms(&d) && d.count==26);
    assert(d.ctl[HH_HALO_STATE].address==0x2800fa8);
    assert(d.ctl[HH_AUDIO_STATE].address==0x280105c);
    assert(d.ctl[HH_CAL_R].address==0x28033f4);
    assert(d.ctl[HH_CAL_EN].address==0x280322c);
    assert(d.ctl[HH_AMBIENT].address==0x280333c);
    assert(d.ctl[HH_ACT_BOOT].address==0x2801274);
    assert(d.ctl[HH_HEARTBEAT].address==0x2800fac);
    assert(d.ctl[HH_QUEUE_WT].address==0x2807404);
    assert(d.ctl[HH_QUEUE_RD].address==0x2807408);
    for (unsigned i=1;i<5;i++) assert(hh_load_coefficients(&d,b.image[i]));
    assert(hh_write32(&d,d.ctl[HH_CAL_R].address,b.cal[0]));
    uint32_t value;assert(d.read(NULL,d.ctl[HH_CAL_R].address,&value) && value==b.cal[0]);
    uint32_t before=writes;
    struct hh_image short_fw={b.image[0].data,b.image[0].size-1};
    assert(!hh_load_fw(&d,short_fw) && writes==before);
    struct hh_image short_bin={b.image[1].data,b.image[1].size-1};
    assert(!hh_load_coefficients(&d,short_bin) && writes==before);
    uint32_t address;
    assert(!hh_memory(0xf0,0,4,&address));
    assert(!hh_memory(5,8192,4,&address));
    assert(!hh_memory(5,UINT32_MAX,4,&address));
    assert(!hh_coefficient_address(&d,5,0xdeadbeef,0,4,&address));
    assert(!hh_coefficient_address(&d,5,0x5f210,0x2000,4,&address));
    assert(!hh_coefficient_address(&d,5,0x5f210,2,4,&address));
    xm[9]=65;assert(!hh_algorithms(&d));
    d=device();assert(hh_load_fw(&d,b.image[0]));
    xm[10]=xm[3];assert(!hh_algorithms(&d));
    d=device();fail_at=writes+3;
    assert(!hh_load_fw(&d,b.image[0]) && writes==fail_at);fail_at=0;
    data[128]^=1;assert(!hh_bundle_open(data,HH_CAPACITY,&b));data[128]^=1;
    assert(!hh_bundle_open(data,100,&b));
    /* Repeated truncated header/region inputs must never issue a write. */
    for (uint32_t i=0;i<300;i++) {
        d=device();before=writes;
        assert(!hh_load_fw(&d,(struct hh_image){b.image[0].data,i}));assert(writes==before);
    }
    free(data);
    puts("HALO real-image load, packed-memory mapping, nine control addresses, tuning/calibration, corruption and transport failures passed.");
    return 0;
}
