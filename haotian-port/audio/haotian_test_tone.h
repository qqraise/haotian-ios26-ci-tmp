/* Optional 48 kHz bring-up signal; enters the ordinary guarded PCM path. */
#ifndef HAOTIAN_TEST_TONE_H
#define HAOTIAN_TEST_TONE_H
#define HT_TONE_RATE 48000u
#define HT_TONE_SEGMENT 9600u
#define HT_TONE_FRAMES (3u * HT_TONE_SEGMENT)
#define HT_TONE_FADE 240u
static bool ht_tone_frame(uint32_t frame,int16_t out[2]) {
    static const int16_t sine[32]={0,799,1567,2276,2896,3406,3784,4017,
        4096,4017,3784,3406,2896,2276,1567,799,0,-799,-1567,-2276,
        -2896,-3406,-3784,-4017,-4096,-4017,-3784,-3406,-2896,-2276,-1567,-799};
    if (!out) return false;
    out[0]=out[1]=0;
    if (frame>=HT_TONE_FRAMES) return false;
    uint32_t local=frame%HT_TONE_SEGMENT,edge=HT_TONE_SEGMENT-1u-local;
    if (edge>local) edge=local;
    if (edge>HT_TONE_FADE) edge=HT_TONE_FADE;
    int32_t sample=(int32_t)sine[frame&31u]*(int32_t)edge/(int32_t)HT_TONE_FADE;
    uint32_t segment=frame/HT_TONE_SEGMENT;
    out[0]=segment==1?0:(int16_t)sample;
    out[1]=segment==0?0:(int16_t)sample;
    return true;
}
#endif
