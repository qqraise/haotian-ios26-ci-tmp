/* SPDX-License-Identifier: GPL-2.0-only
 * CS35L43 HALO image transport. Format/address definitions follow Cirrus'
 * wmfw.h/wm_adsp.c in MiCode audio-kernel d2ddef03a379bc82c7bcd08481e29e08bbff80eb.
 * No operating-system dependencies; caller serializes access and owns power.
 */
#ifndef HAOTIAN_HALO_H
#define HAOTIAN_HALO_H

#define HH_CAPACITY 98304u
#define HH_MAX_ALGS 64u
#define HH_CONTROL_COUNT 9u

struct hh_image { const uint8_t *data; uint32_t size; };
struct hh_bundle { struct hh_image image[6]; uint32_t cal[2]; };
struct hh_algorithm { uint32_t id, version, xb, xs, yb, ys; };
struct hh_control { uint32_t algorithm, offset, address; };
struct hh_device {
    void *context;
    bool (*read)(void *, uint32_t, uint32_t *);
    bool (*write)(void *, uint32_t, const uint8_t *, uint32_t);
    struct hh_algorithm alg[HH_MAX_ALGS + 1];
    uint32_t count;
    struct hh_control ctl[HH_CONTROL_COUNT];
};
enum { HH_HALO_STATE, HH_AUDIO_STATE, HH_CAL_R, HH_CAL_EN, HH_AMBIENT, HH_ACT_BOOT,
    HH_HEARTBEAT, HH_QUEUE_WT, HH_QUEUE_RD };

static uint32_t hh_le32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
static uint32_t hh_be32(const uint8_t *p) {
    return (uint32_t)p[0]<<24 | (uint32_t)p[1]<<16 | (uint32_t)p[2]<<8 | p[3];
}
static uint32_t hh_le16(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1]<<8; }
static uint32_t hh_crc(const uint8_t *p, uint32_t n) {
    uint32_t c = ~0u;
    for (uint32_t i=0; i<n; i++) {
        c ^= p[i];
        for (unsigned j=0; j<8; j++) c = (c>>1) ^ (0xedb88320u & (0u-(c&1u)));
    }
    return ~c;
}
static bool hh_bundle_open(const uint8_t *p, uint32_t capacity, struct hh_bundle *b) {
    static const uint8_t magic[8] = {'H','C','S','3','5','F','W','1'};
    if (capacity<128 || memcmp(p,magic,8)) return false;
    uint32_t total=hh_le32(p+8), end=128;
    if (total<128 || total>capacity || hh_le32(p+12)!=6 ||
        hh_crc(p+32,total-32)!=hh_le32(p+16)) return false;
    for (unsigned i=20;i<32;i++) if (p[i]) return false;
    for (unsigned i=0;i<6;i++) {
        const uint8_t *r=p+32+16*i;
        uint32_t off=hh_le32(r+4), n=hh_le32(r+8);
        if (hh_le32(r)!=i+1 || (off&3) || off<end || off>total ||
            !n || n>total-off || hh_crc(p+off,n)!=hh_le32(r+12)) return false;
        b->image[i]=(struct hh_image){p+off,n};
        end=off+n;
    }
    if (end!=total || b->image[5].size!=8) return false;
    b->cal[0]=hh_le32(b->image[5].data); b->cal[1]=hh_le32(b->image[5].data+4);
    /* Factory format: Q13 resistance / 5.714, approximately 1.396k units/ohm.
     * Bounds only reject absent/implausible calibration; do not substitute K90 data. */
    return b->cal[0]>=2793 && b->cal[0]<=22340 && b->cal[1]>=2793 && b->cal[1]<=22340;
}
static bool hh_memory(uint32_t type, uint32_t word, uint32_t length, uint32_t *address) {
    uint32_t base,limit,stride;
    switch (type) {
    case 5: base=0x2800000;limit=0x2808000;stride=4;break;
    case 6: base=0x3400000;limit=0x3402000;stride=4;break;
    case 16:base=0x3800000;limit=0x3804fec;stride=5;break;
    case 17:base=0x2000000;limit=0x2006000;stride=3;break;
    case 18:base=0x2c00000;limit=0x2c017f4;stride=3;break;
    default:return false;
    }
    if (word>(limit-base)/stride || !length || (length&3)) return false;
    uint32_t reg=base+word*stride;
    if (type==17 || type==18) reg &= ~3u;
    if ((reg&3) || reg>=limit || length>limit-reg) return false;
    *address=reg;return true;
}
static bool hh_string(const uint8_t *p,uint32_t n,uint32_t *at,unsigned bytes,
    const uint8_t **value,uint32_t *length) {
    if (*at>n || bytes>n-*at) return false;
    uint32_t l=bytes==1?p[*at]:hh_le16(p+*at), advance=(l+bytes+3)&~3u;
    if (advance>n-*at) return false;
    if (value) *value=p+*at+bytes;
    if (length) *length=l;
    *at+=advance;return true;
}
static bool hh_metadata(struct hh_device *d,const uint8_t *p,uint32_t n) {
    static const char *const names[HH_CONTROL_COUNT]={
        "HALO_STATE","AUDIO_STATE","CAL_R_SEL","CAL_EN","CAL_AMBIENT","ALLOW_ACT_BOOT",
        "HALO_HEARTBEAT","QUEUE_WT","QUEUE_RD"};
    static const uint32_t ids[HH_CONTROL_COUNT]={0x1820d6,0x5f212,0x5f210,0x5f210,0x5f210,0x5f224,
        0x1820d6,0x5f203,0x5f203};
    if (n<4) return false;
    uint32_t id=hh_le32(p), at=4;
    if (!hh_string(p,n,&at,1,NULL,NULL) || !hh_string(p,n,&at,2,NULL,NULL) ||
        at>n || n-at<4) return false;
    uint32_t count=hh_le32(p+at);at+=4;
    if (count>(n-at)/8) return false;
    for (uint32_t i=0;i<count;i++) {
        if (at>n || n-at<8) return false;
        uint32_t offset=hh_le16(p+at), type=hh_le16(p+at+2), size=hh_le32(p+at+4);
        at+=8;
        if (size>n-at) return false;
        uint32_t cursor=0,len=0;
        const uint8_t *name=NULL,*body=p+at;
        if (!hh_string(body,size,&cursor,1,&name,&len) ||
            !hh_string(body,size,&cursor,1,NULL,NULL) ||
            !hh_string(body,size,&cursor,2,NULL,NULL) || cursor>size || size-cursor<8) return false;
        uint32_t control_length=hh_le32(body+cursor+4);
        for (unsigned c=0;c<HH_CONTROL_COUNT;c++) {
            if (id==ids[c] && len==strlen(names[c]) && !memcmp(name,names[c],len)) {
                if (type!=5 || control_length!=4 || d->ctl[c].algorithm) return false;
                d->ctl[c]=(struct hh_control){id,offset,0};
            }
        }
        at+=size;
    }
    return at==n;
}
static bool hh_validate_fw(struct hh_device *d,struct hh_image f) {
    if (f.size<40 || memcmp(f.data,"WMFW",4) || hh_le32(f.data+4)!=40 ||
        f.data[10]!=4 || f.data[11]!=3) return false;
    memset(d->ctl,0,sizeof(d->ctl));
    uint32_t at=40,seen=0;
    while (at<f.size) {
        if (f.size-at<8) return false;
        const uint8_t *p=f.data+at;
        uint32_t type=p[3],offset=hh_le32(p)&0xffffff,n=hh_le32(p+4),address;
        if (n>f.size-at-8) return false;
        if (type==0xf2) { if (!hh_metadata(d,p+8,n)) return false; }
        else if (type==0xfe || type==0xff) { /* Text, never a register write. */ }
        else {
            if (!hh_memory(type,offset,n,&address)) return false;
            if (type==16) seen|=1;
            if (type==17) seen|=2;
        }
        at+=8+n;
    }
    for (unsigned c=0;c<HH_CONTROL_COUNT;c++) if (!d->ctl[c].algorithm) return false;
    return seen==3;
}
static bool hh_write32(struct hh_device *d,uint32_t reg,uint32_t value) {
    uint8_t p[4]={(uint8_t)(value>>24),(uint8_t)(value>>16),(uint8_t)(value>>8),(uint8_t)value};
    return d->write(d->context,reg,p,4);
}
static bool hh_update(struct hh_device *d,uint32_t reg,uint32_t mask,uint32_t bits) {
    uint32_t old;
    return d->read(d->context,reg,&old) && hh_write32(d,reg,(old&~mask)|(bits&mask));
}
static bool hh_load_fw(struct hh_device *d,struct hh_image f) {
    if (!hh_validate_fw(d,f)) return false;
    for (uint32_t at=40;at<f.size;) {
        const uint8_t *p=f.data+at;
        uint32_t type=p[3],n=hh_le32(p+4),address;
        if (type!=0xf2 && type!=0xfe && type!=0xff) {
            if (!hh_memory(type,hh_le32(p)&0xffffff,n,&address) ||
                !d->write(d->context,address,p+8,n)) return false;
        }
        at+=8+n;
    }
    return true;
}
static bool hh_read_words(struct hh_device *d,uint32_t reg,uint32_t *out,uint32_t n) {
    for (uint32_t i=0;i<n;i++) if (!d->read(d->context,reg+4*i,out+i)) return false;
    return true;
}
static bool hh_algorithms(struct hh_device *d) {
    uint32_t h[10];d->count=0;
    if (!hh_read_words(d,0x2800000,h,10) || h[3]!=0x1820d6 || h[4]!=0x71801 ||
        !h[9] || h[9]>HH_MAX_ALGS) return false;
    d->alg[0]=(struct hh_algorithm){h[3],h[4],h[5],h[6],h[7],h[8]};
    for (uint32_t i=0;i<h[9];i++) {
        uint32_t a[6];
        if (!hh_read_words(d,0x2800028+24*i,a,6)) return false;
        d->alg[i+1]=(struct hh_algorithm){a[0],a[1],a[2],a[3],a[4],a[5]};
    }
    d->count=h[9]+1;
    for (uint32_t i=0;i<d->count;i++) {
        const struct hh_algorithm *a=&d->alg[i];
        if (!a->id || a->xb>=8192 || a->xs>8192-a->xb || a->yb>=2046 || a->ys>2046-a->yb) return false;
        for (uint32_t j=0;j<i;j++) if (d->alg[j].id==a->id) return false;
    }
    for (unsigned c=0;c<HH_CONTROL_COUNT;c++) {
        struct hh_control *ctl=&d->ctl[c];bool found=false;
        for (uint32_t i=0;i<d->count;i++) {
            if (ctl->algorithm==d->alg[i].id && ctl->offset<d->alg[i].xs) {
                ctl->address=0x2800000+4*(d->alg[i].xb+ctl->offset);found=true;break;
            }
        }
        if (!found) return false;
    }
    return true;
}
static bool hh_coefficient_address(struct hh_device *d,uint32_t type,uint32_t id,
    uint32_t off,uint32_t length,uint32_t *address) {
    if (!length || (length&3)) return false;
    for (uint32_t i=0;i<d->count;i++) if (d->alg[i].id==id) {
        const struct hh_algorithm *a=&d->alg[i];
        uint32_t word,size,stride,reg;
        if (type==5 || type==17) { word=a->xb;size=a->xs; }
        else if (type==6 || type==18) { word=a->yb;size=a->ys; }
        else return false;
        stride=(type==5 || type==6)?4:3;
        uint32_t span=(size*stride+3)&~3u;
        if ((off&3) || off>span || length>span-off ||
            !hh_memory(type,word,4,&reg)) return false;
        uint32_t endreg;
        if (!hh_memory(type,word,off+length,&endreg)) return false;
        *address=reg+off;return true;
    }
    return false;
}
static bool hh_coefficients(struct hh_device *d,struct hh_image f,bool write) {
    if (f.size<16 || memcmp(f.data,"WMDR",4) || f.data[11]!=1 || f.data[15]!=4 ||
        (hh_le32(f.data+8)&0xffffff)!=0x71801) return false;
    uint32_t at=hh_le32(f.data+4),seen=0;
    if (at<16 || at>f.size || (at&3)) return false;
    while (at<f.size) {
        if (f.size-at<20) return false;
        const uint8_t *p=f.data+at;
        uint32_t type=hh_le16(p+2),n=hh_le32(p+16),address;
        if (n>f.size-at-20 || n>0xfffffffc-23) return false;
        uint32_t advance=(20+n+3)&~3u;
        if (advance>f.size-at) return false;
        if (type==0xfc00 || type==0xfe00 || type==0xff00) { }
        else {
            if (!hh_coefficient_address(d,type,hh_le32(p+4),hh_le16(p),n,&address)) return false;
            if (write && !d->write(d->context,address,p+20,n)) return false;
            seen++;
        }
        at+=advance;
    }
    return seen!=0;
}
static bool hh_load_coefficients(struct hh_device *d,struct hh_image f) {
    return hh_coefficients(d,f,false) && hh_coefficients(d,f,true);
}
#endif
