/* Haotian CS35L43 bring-up: identity reads only. No output path is enabled.
 * Protocol: MiCode audio-kernel d2ddef03, cs35l43-i2c.c (BE32/BE32).
 * Hardware: Android target FDT cs35l43@40 (B) and cs35l43@42 (T).
 * The opt-in probe temporarily switches GPIO64/65 to open-drain GPIO.
 * Use it only with XNU in control of the pins.
 */
#ifndef HAOTIAN_CS35L43_INC
#define HAOTIAN_CS35L43_INC

struct haotian_amp_target {
	uint8_t address;
	uint8_t reset_gpio;
	uint8_t irq_gpio;
	char prefix;
};

static const struct haotian_amp_target haotian_amp_targets[2] = {
	{ 0x40, 107, 84, 'B' },
	{ 0x42, 108, 66, 'T' },
};

/* Keep the serial transaction and GPIO restoration under the same lock. */
static bool
haotian_amp_identity_xfer(uint8_t address, const uint8_t *write_buf, size_t write_len,
    uint8_t *read_buf, size_t read_len)
{
    lck_mtx_lock(amp_lock);
    if (!gpio_map_locked()) {
        lck_mtx_unlock(amp_lock);
        return false;
    }
    const uint32_t sda_cfg = tlmm_rd(GPIO_CFG(PIN_SDA));
    const uint32_t scl_cfg = tlmm_rd(GPIO_CFG(PIN_SCL));
    const uint32_t sda_latch = tlmm_rd(GPIO_IO(PIN_SDA)) & 2u;
    const uint32_t scl_latch = tlmm_rd(GPIO_IO(PIN_SCL)) & 2u;

    bool ok = i2c_xfer_locked(address, write_buf, write_len, read_buf, read_len);

    /* Release both outputs before restoring their latches and mux. */
    tlmm_wr(GPIO_CFG(PIN_SDA), od_input_cfg(PIN_SDA));
    tlmm_wr(GPIO_CFG(PIN_SCL), od_input_cfg(PIN_SCL));
    tlmm_wr(GPIO_IO(PIN_SDA), sda_latch);
    tlmm_wr(GPIO_IO(PIN_SCL), scl_latch);
    tlmm_wr(GPIO_CFG(PIN_SDA), sda_cfg);
    tlmm_wr(GPIO_CFG(PIN_SCL), scl_cfg);
    lck_mtx_unlock(amp_lock);
    return ok;
}

typedef bool (*haotian_amp_xfer_fn)(uint8_t, const uint8_t *, size_t,
    uint8_t *, size_t);

/* Only DEVID/REVID are permitted. In particular no IRQ status (read/clear),
 * software reset, test-key, OTP, power, boost, mailbox or DSP accesses exist.
 * Success reports observed values; it is not proof that a DSP is running.
 */
static bool
haotian_cs35l43_identity_read(haotian_amp_xfer_fn xfer, uint8_t address,
    uint32_t reg, uint32_t *value)
{
	uint8_t pointer[4], response[4];
	if (xfer == NULL || value == NULL ||
	    (address != 0x40 && address != 0x42) || (reg != 0 && reg != 4)) {
		return false;
	}
	pointer[0] = (uint8_t)(reg >> 24);
	pointer[1] = (uint8_t)(reg >> 16);
	pointer[2] = (uint8_t)(reg >> 8);
	pointer[3] = (uint8_t)reg;
	if (!xfer(address, pointer, sizeof(pointer), response, sizeof(response))) {
		return false;
	}
	*value = ((uint32_t)response[0] << 24) | ((uint32_t)response[1] << 16) |
	    ((uint32_t)response[2] << 8) | response[3];
	return true;
}

/* Return true to consume the target's audio initialization, before the K90
 * reach path can program SMMU, I2S, supplies, resets or the wrong TFA amps.
 * No fallback to K90 is permitted even when identity reads fail.
 */
bool
annibale_audio_haotian_init(void)
{
	uint32_t probe = 0;
	(void)PE_parse_boot_argn("haotian_audio_probe", &probe, sizeof(probe));
	printf("haudio: haotian dual CS35L43; K90 TFA/MI2S playback path blocked\n");
	if (probe == 1) {
		for (unsigned i = 0; i < 2; i++) {
			const struct haotian_amp_target *target = &haotian_amp_targets[i];
			uint32_t devid = 0, revid = 0;
			bool id_ok = haotian_cs35l43_identity_read(haotian_amp_identity_xfer,
			    target->address, 0, &devid);
			bool rev_ok = id_ok && haotian_cs35l43_identity_read(haotian_amp_identity_xfer,
			    target->address, 4, &revid);
			printf("haudio: %c CS35L43 @%#x identity-read=%d/%d observed=%#x/%#x; reset GPIO%u untouched, IRQ GPIO%u untouched\n",
			    target->prefix, target->address, id_ok, rev_ok, devid, revid,
			    target->reset_gpio, target->irq_gpio);
		}
	}
	printf("haudio: playback unavailable: HALO firmware, tuning/calibration and transport pending\n");
	return true;
}
#endif
