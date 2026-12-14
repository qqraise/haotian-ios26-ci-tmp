#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define PIN_SDA 0u
#define PIN_SCL 1u
#define GPIO_CFG(pin) (pin)
#define GPIO_IO(pin) (2u + (pin))
static int lock;
static int *amp_lock = &lock;
static bool locked, mapped = true, transfer_ok = true, line_high = true;
static uint32_t gpio[4] = { 0x55, 0xaa, 2, 0 };
static unsigned transfer_count;
static uint32_t probe_arg;
static uint32_t fail_register = UINT32_MAX;
static uint32_t device_id = 0x35a42;
static uint32_t requested[64];
static void lck_mtx_lock(int *mutex) { assert(mutex == amp_lock && !locked); locked = true; }
static void lck_mtx_unlock(int *mutex) { assert(mutex == amp_lock && locked); locked = false; }
static bool gpio_map_locked(void) { assert(locked); return mapped; }
static uint32_t tlmm_rd(unsigned index) { assert(locked); return gpio[index]; }
static void tlmm_wr(unsigned index, uint32_t value) { assert(locked); gpio[index] = value; }
static uint32_t od_input_cfg(unsigned pin) { assert(locked && pin < 2); return 3; }
static bool gpio_in(unsigned pin) { assert(locked && pin < 2); return line_high; }
static bool PE_parse_boot_argn(const char *name, uint32_t *value, size_t size) {
    assert(size == 4);
    if (!strcmp(name,"haotian_audio_play")) { *value=0;return true; }
    assert(!strcmp(name,"haotian_audio_probe"));
    *value = probe_arg;
    return true;
}
static bool i2c_xfer_locked(uint8_t addr, const uint8_t *w, size_t wn, uint8_t *r, size_t rn) {
    assert(locked && (addr == 0x40 || addr == 0x42) && wn == 4 && rn == 4);
    uint32_t reg = (uint32_t)w[0] << 24 | (uint32_t)w[1] << 16 | (uint32_t)w[2] << 8 | w[3];
    assert(transfer_count < 64);
    requested[transfer_count++] = reg;
    memset(gpio, 0, sizeof(gpio));
    uint32_t val = reg == 0 ? device_id : 0x35a42;
    for (unsigned i = 0; i < 4; i++) {
        r[i] = (uint8_t)(val >> (24 - i * 8));
    }
    return transfer_ok && reg != fail_register;
}
static bool haotian_play_init(void) { assert(false);return false; }
bool annibale_audio_haotian_init(void);
#include "haotian_cs35l43.inc"

static void expect_restored(void) {
    assert(!locked && gpio[0] == 0x55 && gpio[1] == 0xaa && gpio[2] == 2 && gpio[3] == 0);
}

int main(void) {
    assert(annibale_audio_haotian_init() && transfer_count == 0);
    probe_arg = 1;
    assert(annibale_audio_haotian_init() && transfer_count == 4);
    expect_restored();
    probe_arg = 2; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 10);
    assert(requested[2] == 0x2014 && requested[3] == 0x2018 && requested[4] == 0x290c);
    expect_restored();
    probe_arg = 3; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 30);
    assert(requested[5] == 0x2c04 && requested[14] == 0x4c44);
    expect_restored();
    device_id = 0x12345678; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 4);
    device_id = UINT32_MAX; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 4);
    device_id = 0; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 4);
    device_id = 0x35a42; fail_register = HAOTIAN_CS35_BLOCK_ENABLES; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 8);
    expect_restored();
    fail_register = HAOTIAN_CS35_ASP_CONTROL1; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 18);
    expect_restored();
    fail_register = UINT32_MAX;
    uint32_t value = 0; transfer_count = 0;
    assert(!haotian_cs35l43_read(haotian_amp_identity_xfer, 0x40, 0x10010, &value));
    assert(!haotian_cs35l43_read(haotian_amp_identity_xfer, 0x43, HAOTIAN_CS35_DEVID, &value));
    assert(transfer_count == 0);
    line_high = false;
    assert(!haotian_cs35l43_read(haotian_amp_identity_xfer, 0x40, HAOTIAN_CS35_DEVID, &value));
    assert(transfer_count == 1 && value == 0);
    expect_restored();
    line_high = true; transfer_ok = false;
    assert(!haotian_cs35l43_read(haotian_amp_identity_xfer, 0x40, HAOTIAN_CS35_DEVID, &value));
    assert(value == 0);
    expect_restored();
    mapped = false;
    assert(!haotian_cs35l43_read(haotian_amp_identity_xfer, 0x40, HAOTIAN_CS35_DEVID, &value));
    assert(transfer_count == 2);
    expect_restored();
    mapped = true; transfer_ok = true; probe_arg = 4; transfer_count = 0;
    assert(annibale_audio_haotian_init() && transfer_count == 0);
    puts("Identity, bounded route probing, failure suppression and GPIO restoration passed.");
}
