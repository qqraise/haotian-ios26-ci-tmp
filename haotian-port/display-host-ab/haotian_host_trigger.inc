/* Opt-in haotian transport A/B, executed synchronously before flip_start.
 * No pixel/PHY clocks, DSI packets, source addresses or DSC settings change.
 * The MDP-top debug mux layout and disable sequence are from MiCode
 * vendor_opensource_display-drivers edef4355ea99e442683a28609e16a51c6d3b3212.
 * haotian's live DT confirms qcom,sde-off=0x1000.
 */
static TUNABLE(uint32_t, gHaotianHostAB, "fb_host_ab", 0);
enum { HOST_AB_NOT_RUN, HOST_AB_SKIPPED, HOST_AB_RESTORED, HOST_AB_RESTORE_FAILED };
static unsigned gHaotianHostABState = HOST_AB_NOT_RUN;

enum {
    HAB_VSYNC = 0x288, HAB_AUTO = 0x2b4, HAB_WRITE_COUNT = 0x290,
    HAB_WRITE_EXT = 0x2e4, HAB_WRITE_LINE = 0x2b0, HAB_START_POS = 0x2a0,
    HAB_DSPP_MUX = FLIP_MDP + 0x348, HAB_DSPP_STATUS = FLIP_MDP + 0x34c,
    HAB_PERIPH_MUX = FLIP_MDP + 0x418, HAB_CTL_STATUS = 0x064,
};

static uint64_t
haotian_host_ns(uint64_t began)
{
    uint64_t ns;
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
    return ns;
}

struct haotian_host_saved {
    unsigned ctl;
    uint32_t vsync, autorefresh, write_count, write_ext;
};

/* Only debug-mux selection changes here; restore BOTH original selectors. */
static uint32_t
haotian_host_auto_status(void)
{
    const uint32_t periph = flip_rd(HAB_PERIPH_MUX);
    const uint32_t dspp = flip_rd(HAB_DSPP_MUX);
    flip_wr(HAB_PERIPH_MUX, (64u << 4) | (2u << 1) | 1u); /* INTF1, test point 2 */
    flip_wr(HAB_DSPP_MUX, 0x7001u);
    IODelay(1);
    const uint32_t status = flip_rd(HAB_DSPP_STATUS);
    flip_wr(HAB_DSPP_MUX, dspp);
    flip_wr(HAB_PERIPH_MUX, periph);
    return status;
}

static bool
haotian_host_idle(unsigned ctl, unsigned timeout_us)
{
    for (unsigned elapsed = 0; elapsed < timeout_us; elapsed += 50) {
        const uint32_t line = flip_rd(FLIP_INTF(1) + HAB_WRITE_LINE);
        if (!(dcs_rd(DSI_STATUS) & 6u) && (line == 0 || line >= 3200) &&
            !(flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START) & 1u) &&
            flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH) == 0) {
            return true;
        }
        IODelay(50);
    }
    return false;
}

static bool
haotian_host_disable(const haotian_host_saved &saved)
{
    const uint32_t intf = FLIP_INTF(1);
    flip_wr(intf + HAB_VSYNC, saved.vsync & ~(1u << 20));
    flip_wr(intf + HAB_AUTO, saved.autorefresh & ~(1u << 31));
    /* Official sequence 1: external TE off, stop new auto starts, drain pptx. */
    if (!haotian_host_idle(saved.ctl, 50000)) {
        IOLog("HOST_AB disable_failed stage=drain dsi=%08x line=%u ctl_start=%08x flush=%08x\n",
            dcs_rd(DSI_STATUS), flip_rd(intf + HAB_WRITE_LINE),
            flip_rd(FLIP_CTL(saved.ctl) + FLIP_CTL_START),
            flip_rd(FLIP_CTL(saved.ctl) + FLIP_CTL_FLUSH));
        return false;
    }
    /* Official sequence 2: inspect MDP-top bit7; never decode INTF +0x2c0. */
    uint32_t status = haotian_host_auto_status();
    for (unsigned elapsed = 0; (status & (1u << 7)) && elapsed < 20000; elapsed += 100) {
        const uint32_t count = flip_rd(intf + HAB_WRITE_COUNT);
        const uint32_t start = flip_rd(intf + HAB_START_POS);
        flip_wr(intf + HAB_AUTO, saved.autorefresh & ~(1u << 31));
        flip_wr(intf + HAB_WRITE_EXT, start >> 16);
        flip_wr(intf + HAB_WRITE_COUNT, (count & 0xffff0000u) | (start & 0xffffu));
        IODelay(100);
        status = haotian_host_auto_status();
    }
    if (status & (1u << 7)) {
        IOLog("HOST_AB disable_failed stage=autorefresh_status status=%08x\n", status);
        return false;
    }
    flip_wr(intf + HAB_VSYNC, saved.vsync);
    const bool disabled = !(flip_rd(intf + HAB_AUTO) & (1u << 31));
    IOLog("HOST_AB disabled=%u mdp_auto_status=%08x auto=%08x vsync=%08x\n",
        disabled, status, flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_VSYNC));
    return disabled;
}

static bool
haotian_host_restore(const haotian_host_saved &saved)
{
    const uint32_t intf = FLIP_INTF(1);
    /* Let the final posted start complete while external TE still runs. */
    const bool pending_drained = haotian_host_idle(saved.ctl, 50000);
    flip_wr(intf + HAB_VSYNC, saved.vsync & ~(1u << 20));
    flip_wr(intf + HAB_AUTO, saved.autorefresh & ~(1u << 31));
    const bool drained = pending_drained && haotian_host_idle(saved.ctl, 25000);
    /* On a drain timeout, restore the trigger configuration without changing
     * active tear counters; the caller reports the experiment as failed. */
    if (drained) {
        flip_wr(intf + HAB_WRITE_EXT, saved.write_ext);
        flip_wr(intf + HAB_WRITE_COUNT, saved.write_count);
    }
    flip_wr(intf + HAB_AUTO, saved.autorefresh);
    flip_wr(intf + HAB_VSYNC, saved.vsync);
    const bool same = flip_rd(intf + HAB_AUTO) == saved.autorefresh &&
        flip_rd(intf + HAB_VSYNC) == saved.vsync &&
        (!drained || (flip_rd(intf + HAB_WRITE_EXT) == saved.write_ext &&
                      flip_rd(intf + HAB_WRITE_COUNT) == saved.write_count));
    IOLog("HOST_AB restore drained=%u registers_same=%u auto=%08x vsync=%08x\n",
        drained, same, flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_VSYNC));
    return drained && same;
}

struct haotian_host_point {
    uint32_t attempt, start_written, ac, a4, dsi, ctl_start, ctl_flush, scheduler, line;
    uint64_t at_ns, te;
};
static haotian_host_point haotian_host_points[48];

static uint32_t
haotian_host_sample(const char *phase, unsigned ctl, bool manual)
{
    const uint64_t duration = 2000000000ULL, period = 8333333ULL;
    const uint32_t ac_first = dcs_frames(), a4_first = flip_rd(FLIP_INTF(1) + 0x0a4);
    uint64_t te_first = 0, te_prev = 0, te_last = 0;
    uint32_t te_changes = 0, torn = 0, attempts = 0, starts = 0;
    uint32_t pending = 0, missed = 0, samples = 0, max_late_us = 0;
    haotian_panel_timestamp(&te_first);
    te_prev = te_first;
    const uint64_t began = mach_absolute_time();
    uint64_t next = 0, elapsed;
    IOLog("HOST_AB phase_begin name=%s manual=%u ac=%u a4=%u auto=%08x vsync=%08x\n",
        phase, manual, ac_first, a4_first, flip_rd(FLIP_INTF(1) + HAB_AUTO),
        flip_rd(FLIP_INTF(1) + HAB_VSYNC));
    while ((elapsed = haotian_host_ns(began)) < duration) {
        uint64_t ts;
        if (haotian_panel_timestamp(&ts)) {
            if (ts != te_prev) { te_changes++; te_prev = ts; }
        } else {
            torn++;
        }
        if (manual && elapsed >= next) {
            const uint32_t start = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START);
            const uint32_t flush = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH);
            const uint32_t dsi = dcs_rd(DSI_STATUS);
            attempts++;
            const uint32_t late_us = (uint32_t) ((elapsed - next) / 1000);
            if (late_us > max_late_us) { max_late_us = late_us; }
            bool wrote = false;
            /* CTL supports posted start. A busy DSI alone must NOT discard
             * the next frame; that would manufacture a 60-Hz result. */
            if ((start & 1u) || flush != 0) {
                pending++;
            } else {
                flip_wr(FLIP_CTL(ctl) + FLIP_CTL_FLUSH, FLIP_CTL_FLUSH_CTL | 3u);
                flip_wr(FLIP_CTL(ctl) + FLIP_CTL_START, 1u);
                starts++;
                wrote = true;
            }
            if ((attempts <= 8 || attempts % 12 == 0 || attempts >= 233) && samples < 48) {
                haotian_host_point &p = haotian_host_points[samples++];
                p = {attempts, wrote, dcs_frames(), flip_rd(FLIP_INTF(1) + 0x0a4), dsi,
                     start, flush, flip_rd(FLIP_CTL(ctl) + HAB_CTL_STATUS),
                     flip_rd(FLIP_INTF(1) + HAB_WRITE_LINE), elapsed, te_prev};
            }
            next += period;
            while (next <= elapsed) { next += period; missed++; }
        }
        if (manual) { IODelay(50); } else { IOSleep(1); }
    }
    const uint32_t ac_delta = dcs_frames() - ac_first;
    const uint32_t a4_delta = flip_rd(FLIP_INTF(1) + 0x0a4) - a4_first;
    haotian_panel_timestamp(&te_last);
    elapsed = haotian_host_ns(began);
    const uint32_t rate = elapsed ? (uint32_t) ((uint64_t) ac_delta * 1000000000000ULL / elapsed) : 0;
    IOLog("HOST_AB phase_end name=%s manual=%u elapsed_ns=%llu ac_delta=%u a4_delta=%u "
        "rate_millihz=%u attempts=%u starts=%u pending_skips=%u missed_slots=%u max_late_us=%u "
        "te_changes=%u te_first=%llu te_last=%llu torn=%u dsi=%08x ctl_status=%08x\n",
        phase, manual, elapsed, ac_delta, a4_delta, rate, attempts, starts, pending, missed,
        max_late_us, te_changes, te_first, te_last, torn, dcs_rd(DSI_STATUS),
        flip_rd(FLIP_CTL(ctl) + HAB_CTL_STATUS));
    for (unsigned i = 0; i < samples; i++) {
        const haotian_host_point &p = haotian_host_points[i];
        IOLog("HOST_AB sample phase=%s n=%u at_ns=%llu wrote=%u ac=%u a4=%u "
            "dsi=%08x start=%08x flush=%08x scheduler=%08x line=%u te=%llu\n",
            phase, p.attempt, p.at_ns, p.start_written, p.ac, p.a4, p.dsi,
            p.ctl_start, p.ctl_flush, p.scheduler, p.line, p.te);
    }
    return rate;
}

static bool
haotian_host_trigger_ab(void)
{
    if (gHaotianHostAB != 1) { return true; }
    gHaotianHostABState = HOST_AB_SKIPPED;
    unsigned ctl;
    const uint32_t intf = FLIP_INTF(1);
    uint64_t timestamp;
    if (gPanelHaotianConfirmed != 1 || gPanelMode != 120 || gFlip != 2 ||
        flip.ready || !haotian_panel_find_ctl(&ctl) || ctl != 0 ||
        flip_rd(FLIP_CTL(ctl) + FLIP_CTL_INTF_ACTIVE) != 2 ||
        flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FETCH_ACTIVE) != 0x30000 ||
        flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH) != 0 ||
        (flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START) & 1u) ||
        flip_rd(intf + HAB_AUTO) != 0x80000001u ||
        flip_rd(intf + HAB_VSYNC) != 0x00180031u ||
        flip_rd(intf + 0x284) != 9 || flip_rd(intf + HAB_START_POS) != 3200 ||
        flip_rd(intf + HAB_WRITE_EXT) != 0 || !haotian_panel_timestamp(&timestamp) ||
        (dcs_rd(DSI_HW_VERSION) & 0xffff0000u) != 0x20090000u ||
        (dcs_rd(DSI_CTRL) & 5u) != 5u) {
        IOLog("HOST_AB skipped reason=preconditions auto=%08x vsync=%08x ready=%u\n",
            flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_VSYNC), flip.ready);
        return true;
    }
    const haotian_host_saved saved = {ctl, flip_rd(intf + HAB_VSYNC),
        flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_WRITE_COUNT), flip_rd(intf + HAB_WRITE_EXT)};
    IOLog("HOST_AB begin version=1 synchronous=1 ctl=%u packets_unchanged=1 clocks_unchanged=1 "
        "write_count=%08x ctl_status=%08x mdp_auto_status=%08x\n", ctl,
        saved.write_count, flip_rd(FLIP_CTL(ctl) + HAB_CTL_STATUS), haotian_host_auto_status());
    const uint32_t before = haotian_host_sample("auto_before", ctl, false);
    uint32_t manual_rate = 0;
    const bool disabled = haotian_host_disable(saved);
    if (disabled) {
        manual_rate = haotian_host_sample("manual120", ctl, true);
    }
    const bool restored = haotian_host_restore(saved);
    IOSleep(50);
    const uint32_t after = haotian_host_sample("auto_after", ctl, false);
    const bool live = after >= 40000 && after <= 140000;
    const bool coherent = (before > after ? before - after : after - before) <= 5000;
    const bool valid = disabled && restored && live && coherent;
    gHaotianHostABState = restored && live ? HOST_AB_RESTORED : HOST_AB_RESTORE_FAILED;
    IOLog("HOST_AB result valid=%u disabled=%u restored=%u live=%u coherent=%u "
        "before_millihz=%u manual_millihz=%u after_millihz=%u state=%u\n",
        valid, disabled, restored, live, coherent, before, manual_rate, after, gHaotianHostABState);
    return gHaotianHostABState != HOST_AB_RESTORE_FAILED;
}
