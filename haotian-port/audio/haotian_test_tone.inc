#include "haotian_test_tone.h"
/* One 0.6 s sequence: T, B, both. No direct DMA or amplifier bypass. It is
 * enqueued only by explicit boot argument and only into an empty PCM ring. */
static void haotian_queue_test_tone(void) {
    uint32_t enabled=0,queued=0;
    (void)PE_parse_boot_argn("haotian_audio_tone",&enabled,sizeof(enabled));
    if (enabled!=1 || RATE!=HT_TONE_RATE) return;
    lck_spin_lock(audio_spin_lock);
    if (ring_storage && ring_head==ring_tail && RING_FRAMES>=HT_TONE_FRAMES) {
        for (uint32_t i=0;i<HT_TONE_FRAMES;i++) {
            int16_t sample[2];
            (void)ht_tone_frame(i,sample);
            uint32_t at=ring_head&RING_MASK;
            ring_storage[2*at]=sample[0];ring_storage[2*at+1]=sample[1];
            ring_head++;
        }
        queued=HT_TONE_FRAMES;
    }
    lck_spin_unlock(audio_spin_lock);
    say("haotian test tone queued %u frames (T, B, both; normal PCM guard)\n",queued);
}
