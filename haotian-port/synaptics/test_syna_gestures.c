/* Gesture sequences exercise the real decoder and lifecycle, not a copy. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "syna_touch_decode.h"
static void point(uint8_t *p, unsigned id, unsigned x, unsigned y)
{
    p[0]=(uint8_t)(0x10|id); p[1]=(uint8_t)x; p[2]=(uint8_t)(x>>8);
    p[3]=(uint8_t)y; p[4]=(uint8_t)(y>>8); p[5]=20; p[6]=0; p[7]=8; p[8]=8;
}
int main(void)
{
    uint8_t config[128]={0x10,8,0x1b,48,0x18,8,1,6,4,7,4,8,16,9,16,10,16,11,8,12,8,3,0};
    assert(syna_touch_config_supported(config,sizeof(config)));
    uint8_t p[26]={0}; struct syna_touch_state s={0};
    struct syna_touch_frame f; struct syna_touch_event e[10]; uint32_t n;
    p[7]=1; point(p+8,2,100,200);
    assert(syna_touch_decode(p,17,&f) && syna_touch_step(&s,&f,e,10,&n));
    assert(n==1 && e[0].type==1 && e[0].index==2);
    unsigned oldx=e[0].x,oldy=e[0].y;
    for (unsigned j=1;j<=20;j++) {
        point(p+8,2,100+20*j,200+40*j);
        assert(syna_touch_decode(p,17,&f) && syna_touch_step(&s,&f,e,10,&n));
        assert(n==1 && e[0].type==2 && e[0].index==2 && e[0].x>oldx && e[0].y>oldy);
        oldx=e[0].x;oldy=e[0].y;
    }
    /* Noncontiguous IDs, then reversed wire order: identity must not swap. */
    p[7]=2; point(p+8,8,1100,2400);point(p+17,2,600,1200);
    assert(syna_touch_decode(p,26,&f) && syna_touch_step(&s,&f,e,10,&n));
    assert(n==2 && e[0].index==2 && e[0].type==2 && e[1].index==8 && e[1].type==1);
    uint32_t finger8x=e[1].x,finger8y=e[1].y;
    point(p+8,2,650,1250);point(p+17,8,1000,2300);
    assert(syna_touch_decode(p,26,&f) && syna_touch_step(&s,&f,e,10,&n));
    assert(n==2 && e[0].index==2 && e[1].index==8 && e[0].type==2 && e[1].type==2);
    assert(e[1].x<finger8x && e[1].y<finger8y);
    uint32_t finger2x=e[0].x,finger2y=e[0].y;
    p[7]=1;point(p+8,8,900,2200);
    assert(syna_touch_decode(p,17,&f) && syna_touch_step(&s,&f,e,10,&n));
    assert(n==2 && e[0].index==2 && e[0].type==3 && e[0].x==finger2x && e[0].y==finger2y);
    assert(e[1].index==8 && e[1].type==2 && s.last.mask==(1u<<8));
    p[7]=0;
    assert(syna_touch_decode(p,8,&f) && syna_touch_step(&s,&f,e,10,&n));
    assert(n==1 && e[0].index==8 && e[0].type==3);
    puts("PASS 20-frame drag, noncontiguous IDs, reordered two-finger motion, independent lift, final release");
}
