/* Haotian CS35L43 bring-up: identity, power and serial-interface reads.
 * Protocol: MiCode audio-kernel d2ddef03, cs35l43-i2c.c (BE32/BE32).
 * Hardware: Android target FDT cs35l43@40 (B) and cs35l43@42 (T).
 * The opt-in probe temporarily switches GPIO64/65 to open-drain GPIO.
 * Use it only with XNU in control of the pins.
 */
#ifndef HAOTIAN_CS35L43_INC
#define HAOTIAN_CS35L43_INC

/* Register addresses from MiCode cs35l43.h at d2ddef03. */
enum {
    HAOTIAN_CS35_DEVID = 0x0000,
    HAOTIAN_CS35_REVID = 0x0004,
    HAOTIAN_CS35_GLOBAL_ENABLES = 0x2014,
    HAOTIAN_CS35_BLOCK_ENABLES = 0x2018,
    HAOTIAN_CS35_PWRMGT_STS = 0x290c,
    HAOTIAN_CS35_REFCLK_INPUT = 0x2c04,
    HAOTIAN_CS35_GLOBAL_SAMPLE_RATE = 0x2c0c,
    HAOTIAN_CS35_ASP_ENABLES1 = 0x4800,
    HAOTIAN_CS35_ASP_CONTROL1 = 0x4804,
    HAOTIAN_CS35_ASP_CONTROL2 = 0x4808,
    HAOTIAN_CS35_ASP_FRAME_CONTROL5 = 0x4820,
    HAOTIAN_CS35_ASP_DATA_CONTROL5 = 0x4840,
    HAOTIAN_CS35_DACPCM1_INPUT = 0x4c00,
    HAOTIAN_CS35_DSP1RX1_INPUT = 0x4c40,
    HAOTIAN_CS35_DSP1RX2_INPUT = 0x4c44,
    /* DEVID observed on both stock haotian amplifiers, 2026-12-14. */
    HAOTIAN_CS35_EXPECTED_DEVID = 0x35a42,
};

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

    /* A clocked STOP can still leave SDA held low. */
    if (ok) {
        ok = gpio_in(PIN_SDA) && gpio_in(PIN_SCL);
    }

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

/* Allow only the vendor's identity and power-state registers. */
static bool
haotian_cs35l43_is_readable(uint32_t reg)
{
    switch (reg) {
    case HAOTIAN_CS35_DEVID:
    case HAOTIAN_CS35_REVID:
    case HAOTIAN_CS35_GLOBAL_ENABLES:
    case HAOTIAN_CS35_BLOCK_ENABLES:
    case HAOTIAN_CS35_PWRMGT_STS:
    case HAOTIAN_CS35_REFCLK_INPUT:
    case HAOTIAN_CS35_GLOBAL_SAMPLE_RATE:
    case HAOTIAN_CS35_ASP_ENABLES1:
    case HAOTIAN_CS35_ASP_CONTROL1:
    case HAOTIAN_CS35_ASP_CONTROL2:
    case HAOTIAN_CS35_ASP_FRAME_CONTROL5:
    case HAOTIAN_CS35_ASP_DATA_CONTROL5:
    case HAOTIAN_CS35_DACPCM1_INPUT:
    case HAOTIAN_CS35_DSP1RX1_INPUT:
    case HAOTIAN_CS35_DSP1RX2_INPUT:
        return true;
    default:
        return false;
    }
}
static bool
haotian_cs35l43_read(haotian_amp_xfer_fn xfer, uint8_t address,
    uint32_t reg, uint32_t *value)
{
	uint8_t pointer[4], response[4];
	if (xfer == NULL || value == NULL ||
	    (address != 0x40 && address != 0x42) || !haotian_cs35l43_is_readable(reg)) {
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

static bool
haotian_cs35l43_log_state(haotian_amp_xfer_fn xfer,
    const struct haotian_amp_target *target)
{
    uint32_t global, blocks, power;
    if (!haotian_cs35l43_read(xfer, target->address, HAOTIAN_CS35_GLOBAL_ENABLES, &global) ||
        !haotian_cs35l43_read(xfer, target->address, HAOTIAN_CS35_BLOCK_ENABLES, &blocks) ||
        !haotian_cs35l43_read(xfer, target->address, HAOTIAN_CS35_PWRMGT_STS, &power)) {
        return false;
    }
    printf("haudio: %c power-state global=%#x blocks=%#x power=%#x amp_en=%u\n",
        target->prefix, global, blocks, power, blocks & 1u);
    return true;
}

/* These are configuration registers, not IRQ read/clear or DSP mailboxes.
 * Raw values describe inherited routing only; they do not prove HALO readiness.
 */
static bool
haotian_cs35l43_log_route(haotian_amp_xfer_fn xfer,
    const struct haotian_amp_target *target)
{
    static const uint32_t registers[] = {
        HAOTIAN_CS35_REFCLK_INPUT, HAOTIAN_CS35_GLOBAL_SAMPLE_RATE,
        HAOTIAN_CS35_ASP_ENABLES1, HAOTIAN_CS35_ASP_CONTROL1,
        HAOTIAN_CS35_ASP_CONTROL2, HAOTIAN_CS35_ASP_FRAME_CONTROL5,
        HAOTIAN_CS35_ASP_DATA_CONTROL5, HAOTIAN_CS35_DACPCM1_INPUT,
        HAOTIAN_CS35_DSP1RX1_INPUT, HAOTIAN_CS35_DSP1RX2_INPUT,
    };
    for (unsigned i = 0; i < sizeof(registers) / sizeof(registers[0]); i++) {
        uint32_t value;
        if (!haotian_cs35l43_read(xfer, target->address, registers[i], &value)) {
            printf("haudio: %c route-read failed reg=%#x\n", target->prefix, registers[i]);
            return false;
        }
        printf("haudio: %c route reg=%#x value=%#x\n", target->prefix, registers[i], value);
    }
    return true;
}

/* Return true to consume the target's audio initialization, before the K90
 * reach path can program SMMU, I2S, supplies, resets or the wrong TFA amps.
 * No fallback to K90 is permitted even when identity reads fail.
 */
bool
annibale_audio_haotian_init(void)
{
	uint32_t playback = 0;
	(void)PE_parse_boot_argn("haotian_audio_play", &playback, sizeof(playback));
	if (playback == 1) {
		/* false permits the target TDM feeder, never the legacy amp route. */
		return !haotian_play_init();
	}
	uint32_t probe = 0;
	(void)PE_parse_boot_argn("haotian_audio_probe", &probe, sizeof(probe));
	printf("haudio: haotian dual CS35L43; K90 TFA/MI2S playback path blocked\n");
	if (probe >= 1 && probe <= 3) {
		for (unsigned i = 0; i < 2; i++) {
			const struct haotian_amp_target *target = &haotian_amp_targets[i];
			uint32_t devid = 0, revid = 0;
			bool id_ok = haotian_cs35l43_read(haotian_amp_identity_xfer,
			    target->address, HAOTIAN_CS35_DEVID, &devid);
			bool rev_ok = id_ok && haotian_cs35l43_read(haotian_amp_identity_xfer,
			    target->address, HAOTIAN_CS35_REVID, &revid);
			printf("haudio: %c CS35L43 @%#x identity-read=%d/%d observed=%#x/%#x; reset GPIO%u untouched, IRQ GPIO%u untouched\n",
			    target->prefix, target->address, id_ok, rev_ok, devid, revid,
			    target->reset_gpio, target->irq_gpio);
			if (!rev_ok || devid != HAOTIAN_CS35_EXPECTED_DEVID) {
				printf("haudio: %c identity unconfirmed; further reads suppressed\n", target->prefix);
				continue;
			}
			if (probe >= 2) {
				if (!haotian_cs35l43_log_state(haotian_amp_identity_xfer, target)) {
					printf("haudio: %c power-state read failed\n", target->prefix);
					continue;
				}
			}
			if (probe == 3) {
				(void)haotian_cs35l43_log_route(haotian_amp_identity_xfer, target);
			}
		}
	}
	printf("haudio: playback unavailable: HALO firmware, tuning/calibration and transport pending\n");
	return true;
}
#endif
