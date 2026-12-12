/*
 * Xiaomi 15 Pro (haotian) panel mode switch.
 *
 * Android's qcom,mdss_dsi_o2_42_02_0a_dsc_cmd DTB uses the following DCS
 * sequence for wqhd_normal_120hz_index_01. Software pacing does not prove
 * the panel mode. Keep this path opt-in: fb_mode=120 is required, and log
 * the hardware frame count after sending the sequence.
 */

static TUNABLE(uint32_t, gPanelMode, "fb_mode", 0);

/* Target-panel candidate, not a confirmed explanation of 60 Hz transport.
 * haotian Android DT: mi,mdss-dsi-disable-mafr-mode-command, HS DCS 6b 00.
 * A bootloader may leave MAFR enabled independently of the normal120 switch.
 * Require explicit target confirmation and both mode/candidate flags.
 */
static TUNABLE(uint32_t, gPanelHaotianConfirmed, "fb_haotian", 0);
static TUNABLE(uint32_t, gPanelMafrOff, "fb_mafr_off", 0);

static bool
haotian_panel_exit_mafr(void)
{
    if (gPanelHaotianConfirmed != 1 || gPanelMode != 120 || gPanelMafrOff != 1) {
        return true;
    }
    static const uint32_t packet = 0x8015006bu; /* LAST, short DCS 6b 00 */
    struct dcs_regs before, after;
    dcs_snap(&before);
    const char *why = dcs_send(&packet, 1, 4);
    dcs_snap(&after);
    if (why == NULL) {
        why = dcs_problem(&before, &after);
    }
    if (why != NULL) {
        IOLog("MiniIOMobileFramebuffer: haotian MAFR candidate failed: %s; mode sequence stopped\n", why);
        return false;
    }
    IOLog("MiniIOMobileFramebuffer: haotian MAFR candidate: target DT HS DCS 6b00 sent; effect unverified\n");
    IODelay(100);
    return true;
}

/* Read-only timing evidence; never infer refresh from fb_hz alone. */
static void
haotian_panel_timing_snapshot(const char *phase)
{
    static const uint32_t offsets[] = {
        0x000, 0x004, 0x008, 0x00c, 0x060, 0x084, 0x0ac,
        0x26c, 0x280, 0x284, 0x288, 0x28c, 0x294, 0x298, 0x2b4
    };
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++) {
        IOLog("MiniIOMobileFramebuffer: haotian timing %s INTF1[%03x]=%08x\n",
            phase, offsets[i], flip_rd(FLIP_INTF(1) + offsets[i]));
    }
}

static TUNABLE(uint32_t, gPanelTeTrace, "fb_te_trace", 0);

/* Already-enabled hardware timestamps only. Never enable or reconfigure TE.
 * Read high/low/high with bounded retries to avoid torn 64-bit timestamps.
 */
static bool
haotian_panel_timestamp(uint64_t *out)
{
    for (unsigned retry = 0; retry < 3; retry++) {
        uint32_t hi = flip_rd(FLIP_INTF(1) + 0x218);
        uint32_t lo = flip_rd(FLIP_INTF(1) + 0x214);
        if (hi == flip_rd(FLIP_INTF(1) + 0x218)) {
            *out = ((uint64_t)hi << 32) | lo;
            return true;
        }
    }
    return false;
}

static void
haotian_panel_te_probe(const char *phase)
{
    struct edge { uint64_t ts, at_ns; uint32_t a4, ac; } events[64];
    uint64_t initial_ts, prev_ts, ts, began, elapsed_ns;
    uint32_t initial_a4, initial_ac, count = 0, unstable = 0, dropped = 0;
    uint32_t ts_ctrl;
    if (gPanelTeTrace == 0) { return; }
    ts_ctrl = flip_rd(FLIP_INTF(1) + 0x210);
    if (!(ts_ctrl & 1) || !haotian_panel_timestamp(&initial_ts)) {
        IOLog("MiniIOMobileFramebuffer: haotian TE %s skipped timestamp disabled/unstable ctrl=%08x\n", phase, ts_ctrl);
        return;
    }
    prev_ts = initial_ts;
    initial_a4 = flip_rd(FLIP_INTF(1) + 0x0a4);
    initial_ac = dcs_frames();
    began = mach_absolute_time();
    /* Approx. 200ms, 200 sleeps maximum. Buffer/logging remain bounded even
     * if the timestamp updates faster than expected. No logging in polling.
     */
    for (unsigned poll = 0; poll < 200; poll++) {
        IOSleep(1);
        if (!haotian_panel_timestamp(&ts)) { unstable++; continue; }
        if (ts == prev_ts) { continue; }
        prev_ts = ts;
        if (count == 64) { dropped++; continue; }
        events[count].ts = ts;
        absolutetime_to_nanoseconds(mach_absolute_time() - began, &events[count].at_ns);
        events[count].a4 = flip_rd(FLIP_INTF(1) + 0x0a4);
        events[count].ac = dcs_frames();
        count++;
    }
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &elapsed_ns);
    uint32_t final_a4 = flip_rd(FLIP_INTF(1) + 0x0a4), final_ac = dcs_frames();
    IOLog("MiniIOMobileFramebuffer: haotian TE %s summary events=%u dropped=%u unstable=%u "
        "elapsed_us=%llu A4_delta=%u AC_delta=%u ts_ctrl=%08x initial_ts=%llu\n",
        phase, count, dropped, unstable, elapsed_ns / NSEC_PER_USEC,
        final_a4 - initial_a4, final_ac - initial_ac, ts_ctrl, initial_ts);
    prev_ts = initial_ts;
    for (unsigned i = 0; i < count; i++) {
        IOLog("MiniIOMobileFramebuffer: haotian TE %s edge=%u at_us=%llu ts=%llu "
            "delta_ticks=%llu a4=%u ac=%u\n", phase, i, events[i].at_ns / NSEC_PER_USEC,
            events[i].ts, events[i].ts - prev_ts, events[i].a4, events[i].ac);
        prev_ts = events[i].ts;
    }
    /* SM8750 official dsi_ctrl_reg.h offsets. Snapshots only, no writes. */
    static const uint32_t offsets[] = { 0x040, 0x044, 0x058, 0x05c, 0x060, 0x064, 0x084, 0x11c, 0x1b8 };
    for (unsigned i = 0; i < sizeof(offsets)/sizeof(offsets[0]); i++) {
        IOLog("MiniIOMobileFramebuffer: haotian TE %s DSI0[%03x]=%08x\n", phase, offsets[i], dcs_rd(offsets[i]));
    }
}

/* dcs_start() runs before flip_start() discovers the flip CTL.
 * Resolve INTF1's current route from the same CTL register used by flip_start().
 * A missing or ambiguous route cannot provide CTL evidence for INTF1.
 */
static bool
haotian_panel_find_ctl(unsigned *ctl)
{
    const unsigned ctl_count = 6;
    unsigned match = ctl_count;
    for (unsigned candidate = 0; candidate < ctl_count; candidate++) {
        if (!(flip_rd(FLIP_CTL(candidate) + FLIP_CTL_INTF_ACTIVE) & (1u << 1))) {
            continue;
        }
        if (match != ctl_count) {
            return false;
        }
        match = candidate;
    }
    if (match == ctl_count) {
        return false;
    }
    *ctl = match;
    return true;
}

/* Read-only host correlation; polling observations are not atomic edge times.
 * DSI_STATUS bit2 is official cmd-mode MDP busy (dsi_ctrl_hw_cmn.c:1914).
 */
static TUNABLE(uint32_t, gPanelTransferTrace, "fb_transfer_trace", 0);

static void
haotian_panel_transfer_probe(const char *phase)
{
    struct sample { uint64_t at_ns, ts; uint32_t a4, ac, status, flush, start, flags; };
    struct sample events[64], prev = {}, now = {};
    uint32_t count = 0, dropped = 0, unstable = 0, te_edges = 0;
    uint32_t busy_changes = 0, complete_spans = 0, left_censored = 0;
    uint64_t began, ns, last_ns = 0, max_gap_ns = 0, busy_began = 0;
    uint64_t min_busy_ns = ~0ULL, max_busy_ns = 0;
    if (gPanelTransferTrace != 1 || gPanelTeTrace != 1 ||
        gPanelHaotianConfirmed != 1 || gPanelMode != 120) { return; }
    unsigned ctl;
    if (!haotian_panel_find_ctl(&ctl) || !(flip_rd(FLIP_INTF(1) + 0x210) & 1) ||
        !haotian_panel_timestamp(&prev.ts)) {
        IOLog("MiniIOMobileFramebuffer: haotian transfer %s skipped: no unique INTF1 CTL or usable timestamp\n", phase);
        return;
    }
    prev.a4 = flip_rd(FLIP_INTF(1) + 0x0a4);
    prev.ac = dcs_frames();
    prev.status = dcs_rd(DSI_STATUS);
    prev.flush = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH);
    prev.start = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START);
    bool busy = (prev.status & 4) != 0;
    bool span_censored = busy;
    left_censored = busy ? 1 : 0;
    events[count++] = prev;
    began = mach_absolute_time();
    for (unsigned poll = 0; poll < 200; poll++) {
        IOSleep(1);
        if (!haotian_panel_timestamp(&now.ts)) { unstable++; continue; }
        now.a4 = flip_rd(FLIP_INTF(1) + 0x0a4);
        now.ac = dcs_frames();
        now.status = dcs_rd(DSI_STATUS);
        now.flush = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH);
        now.start = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START);
        absolutetime_to_nanoseconds(mach_absolute_time() - began, &now.at_ns);
        uint64_t gap = now.at_ns - last_ns;
        if (gap > max_gap_ns) { max_gap_ns = gap; }
        last_ns = now.at_ns;
        bool next_busy = (now.status & 4) != 0;
        if (next_busy != busy) {
            busy_changes++;
            if (next_busy) {
                busy_began = now.at_ns;
                span_censored = false;
            } else if (!span_censored) {
                uint64_t span = now.at_ns - busy_began;
                if (span < min_busy_ns) { min_busy_ns = span; }
                if (span > max_busy_ns) { max_busy_ns = span; }
                complete_spans++;
            }
            busy = next_busy;
        }
        now.flags = (now.ts != prev.ts ? 1u : 0u) |
            (now.a4 != prev.a4 ? 2u : 0u) | (now.ac != prev.ac ? 4u : 0u) |
            (now.status != prev.status ? 8u : 0u) |
            (now.flush != prev.flush ? 16u : 0u) | (now.start != prev.start ? 32u : 0u);
        if (now.flags & 1) { te_edges++; }
        if (now.flags) {
            if (count < 64) { events[count++] = now; } else { dropped++; }
        }
        prev = now;
    }
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &ns);
    IOLog("MiniIOMobileFramebuffer: haotian transfer %s summary records=%u dropped=%u unstable=%u "
        "elapsed_us=%llu te_changes=%u busy_changes=%u complete_busy_spans=%u "
        "busy_observed_min_us=%llu busy_observed_max_us=%llu max_poll_gap_us=%llu "
        "left_censored=%u right_censored=%u ctl=%u\n", phase, count, dropped, unstable,
        ns / NSEC_PER_USEC, te_edges, busy_changes, complete_spans,
        complete_spans ? min_busy_ns / NSEC_PER_USEC : 0,
        max_busy_ns / NSEC_PER_USEC, max_gap_ns / NSEC_PER_USEC,
        left_censored, busy ? 1 : 0, ctl);
    for (unsigned i = 0; i < count; i++) {
        const struct sample &s = events[i];
        IOLog("MiniIOMobileFramebuffer: haotian transfer %s record=%u at_us=%llu ts=%llu "
            "a4=%u ac=%u dsi_status=%08x mdp_busy=%u ctl_flush=%08x ctl_start=%08x flags=%02x\n",
            phase, i, s.at_ns / NSEC_PER_USEC, s.ts, s.a4, s.ac, s.status,
            (s.status & 4) != 0, s.flush, s.start, s.flags);
    }
}

/* Read-only rearm evidence; host-time and TE/status brackets expose read skew.
 * Official fixed-commit INTF offsets: AUTOREFRESH_STATUS=0x2c0, LINE_COUNT=0x2b0.
 * Opaque status only; do not borrow the separate MDP-top status bit decoder.
 */
static TUNABLE(uint32_t, gPanelRearmTrace, "fb_rearm_trace", 0);

struct haotian_rearm_sample {
    uint64_t begin_ns, end_ns, ts_first, ts_last;
    uint32_t a4, ac, status_first, status_last, flush, start, autorefresh, line, flags, unstable_before;
};

static bool
haotian_panel_rearm_read(unsigned ctl, uint64_t began, struct haotian_rearm_sample *s)
{
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &s->begin_ns);
    bool first_ok = haotian_panel_timestamp(&s->ts_first);
    s->status_first = dcs_rd(DSI_STATUS);
    s->a4 = flip_rd(FLIP_INTF(1) + 0x0a4);
    s->ac = dcs_frames();
    s->autorefresh = flip_rd(FLIP_INTF(1) + 0x2c0);
    s->line = flip_rd(FLIP_INTF(1) + 0x2b0);
    s->flush = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH);
    s->start = flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START);
    s->status_last = dcs_rd(DSI_STATUS);
    bool last_ok = haotian_panel_timestamp(&s->ts_last);
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &s->end_ns);
    return first_ok && last_ok;
}

static void
haotian_panel_rearm_probe(const char *phase)
{
    struct haotian_rearm_sample events[64], prev = {}, now = {};
    uint32_t count = 0, dropped = 0, unstable = 0, valid = 0;
    uint32_t mixed_te = 0, mixed_status = 0, clean = 0;
    uint64_t began, elapsed_ns, max_gap_ns = 0, max_read_ns = 0;
    if (gPanelRearmTrace != 1 || gPanelTransferTrace != 1 || gPanelTeTrace != 1 ||
        gPanelHaotianConfirmed != 1 || gPanelMode != 120) { return; }
    unsigned ctl;
    if (!haotian_panel_find_ctl(&ctl) || !(flip_rd(FLIP_INTF(1) + 0x210) & 1)) {
        IOLog("MiniIOMobileFramebuffer: haotian rearm %s skipped: no unique INTF1 CTL or usable timestamp\n", phase);
        return;
    }
    /* Exactly one raw snapshot per window. Documented same INTF mapping only. */
    static const uint32_t offsets[] = {
        0x284, 0x288, 0x28c, 0x290, 0x294, 0x298, 0x29c, 0x2a0, 0x2a4, 0x2b4, 0x2e0, 0x2e4
    };
    uint32_t snapshot[sizeof(offsets)/sizeof(offsets[0])];
    for (unsigned i = 0; i < sizeof(offsets)/sizeof(offsets[0]); i++) {
        snapshot[i] = flip_rd(FLIP_INTF(1) + offsets[i]);
    }
    began = mach_absolute_time();
    for (unsigned poll = 0; poll <= 200; poll++) {
        if (poll) { IOSleep(1); }
        if (!haotian_panel_rearm_read(ctl, began, &now)) {
            unstable++;
            uint64_t read_ns = now.end_ns - now.begin_ns;
            if (read_ns > max_read_ns) { max_read_ns = read_ns; }
            continue;
        }
        uint64_t read_ns = now.end_ns - now.begin_ns;
        if (read_ns > max_read_ns) { max_read_ns = read_ns; }
        if (valid) {
            uint64_t gap_ns = now.begin_ns - prev.end_ns;
            if (gap_ns > max_gap_ns) { max_gap_ns = gap_ns; }
        }
        bool te_mixed = now.ts_first != now.ts_last;
        bool status_mixed = now.status_first != now.status_last;
        if (te_mixed) { mixed_te++; }
        if (status_mixed) { mixed_status++; }
        if (!te_mixed && !status_mixed) { clean++; }
        now.unstable_before = unstable;
        now.flags = (valid && now.ts_last != prev.ts_last ? 1u : 0u) |
            (valid && now.a4 != prev.a4 ? 2u : 0u) |
            (valid && now.ac != prev.ac ? 4u : 0u) |
            (valid && now.status_last != prev.status_last ? 8u : 0u) |
            (valid && now.flush != prev.flush ? 16u : 0u) |
            (valid && now.start != prev.start ? 32u : 0u) |
            (valid && now.autorefresh != prev.autorefresh ? 64u : 0u) |
            (te_mixed ? 128u : 0u) | (status_mixed ? 256u : 0u) |
            (valid && (prev.ts_first != prev.ts_last || prev.status_first != prev.status_last) ? 512u : 0u) |
            ((valid ? now.unstable_before != prev.unstable_before : unstable != 0) ? 1024u : 0u);
        if (!valid || now.flags) {
            if (count < 64) { events[count++] = now; } else { dropped++; }
        }
        prev = now;
        valid++;
    }
    absolutetime_to_nanoseconds(mach_absolute_time() - began, &elapsed_ns);
    IOLog("MiniIOMobileFramebuffer: haotian rearm %s summary records=%u dropped=%u unstable=%u "
        "valid_samples=%u clean_samples=%u mixed_te=%u mixed_status=%u elapsed_ns=%llu "
        "max_poll_gap_ns=%llu max_read_span_ns=%llu ctl=%u\n", phase, count, dropped,
        unstable, valid, clean, mixed_te, mixed_status, elapsed_ns, max_gap_ns, max_read_ns, ctl);
    for (unsigned i = 0; i < sizeof(offsets)/sizeof(offsets[0]); i++) {
        IOLog("MiniIOMobileFramebuffer: haotian rearm %s INTF1[%03x]=%08x\n", phase, offsets[i], snapshot[i]);
    }
    for (unsigned i = 0; i < count; i++) {
        const struct haotian_rearm_sample &s = events[i];
        IOLog("MiniIOMobileFramebuffer: haotian rearm %s record=%u begin_ns=%llu end_ns=%llu "
            "ts_first=%llu ts_last=%llu a4=%u ac=%u status_first=%08x status_last=%08x "
            "ctl_flush=%08x ctl_start=%08x autorefresh=%08x line_count=%08x unstable_before=%u flags=%03x\n",
            phase, i, s.begin_ns, s.end_ns, s.ts_first, s.ts_last, s.a4, s.ac,
            s.status_first, s.status_last, s.flush, s.start, s.autorefresh, s.line, s.unstable_before, s.flags);
    }
}

static TUNABLE(uint32_t, gPanelRateTrace, "fb_rate_trace", 0);

/* Read-only command-mode evidence, bounded to one second per sample.
 * INTF frame count reports transport, not direct optical panel refresh.
 * Do not interpret the RD_PTR upper half as frames on this DPU revision
 * until the Android register reference confirms its layout.
 */
static void
haotian_panel_rate_sample(const char *phase)
{
    if (gPanelRateTrace == 0) { return; }
    if (gPanelRearmTrace == 1) { haotian_panel_rearm_probe(phase); }
    else if (gPanelTransferTrace == 1) { haotian_panel_transfer_probe(phase); }
    else { haotian_panel_te_probe(phase); }
    uint32_t first = dcs_frames(), prev = first;
    uint32_t mdp_first = flip_rd(FLIP_INTF(1) + 0x0a4), mdp_prev = mdp_first;
    uint64_t began = mach_absolute_time(), last = began, now, ns;
    for (unsigned i = 0; i < 8; i++) {
        IOSleep(125);
        uint32_t frame = dcs_frames();
        uint32_t mdp = flip_rd(FLIP_INTF(1) + 0x0a4);
        now = mach_absolute_time();
        absolutetime_to_nanoseconds(now - last, &ns);
        IOLog("MiniIOMobileFramebuffer: haotian rate %s sample %u frames +%u in %llu us; "
            "mdp_a4 +%u rdptr %08x wrptr %08x sync %08x auto %08x dsi_status %08x\n",
            phase, i, frame - prev, ns / NSEC_PER_USEC,
            mdp - mdp_prev,
            flip_rd(FLIP_INTF(1) + 0x298), flip_rd(FLIP_INTF(1) + 0x2b0),
            flip_rd(FLIP_INTF(1) + 0x288), flip_rd(FLIP_INTF(1) + 0x2b4),
            dcs_rd(DSI_STATUS));
        IOLog("MiniIOMobileFramebuffer: haotian rate %s sample %u rdptr_ext %08x "
            "ts_ctrl %08x panel_ts_hi_lo %08x:%08x mdp_ts_hi_lo %08x:%08x\n",
            phase, i, flip_rd(FLIP_INTF(1) + 0x2dc), flip_rd(FLIP_INTF(1) + 0x210),
            flip_rd(FLIP_INTF(1) + 0x218), flip_rd(FLIP_INTF(1) + 0x214),
            flip_rd(FLIP_INTF(1) + 0x220), flip_rd(FLIP_INTF(1) + 0x21c));
        prev = frame;
        mdp_prev = mdp;
        last = now;
    }
    absolutetime_to_nanoseconds(last - began, &ns);
    uint64_t rate = ns ? (uint64_t)(prev - first) * 1000000000000ULL / ns : 0;
    uint64_t mdp_rate = ns ? (uint64_t)(mdp_prev - mdp_first) * 1000000000000ULL / ns : 0;
    IOLog("MiniIOMobileFramebuffer: haotian rate %s total +%u in %llu us = %llu millihertz; "
        "ac_120=%u mdp_a4_millihertz=%llu panel_refresh=unverified\n", phase, prev - first,
        ns / NSEC_PER_USEC, rate, rate >= 114000 && rate <= 126000, mdp_rate);
}

static bool
haotian_panel_mode_120(void)
{
	/* Short packet: LAST | type << 16 | data1 << 8 | data0.
	 * Same embedding as dcs_read's 0x80370002; no LONG bit or payload word.
	 * dcs_send pads the FIFO to a word pair; DMA length remains 4 bytes.
	 */
	static const uint32_t packets[] = {
		0x8015006du, /* DCS 6d 00 */
		0x8015146fu, /* DCS 6f 14 */
		0x80156635u, /* DCS 35 66 */
		0x8015046fu, /* DCS 6f 04 */
		0x80150035u, /* DCS 35 00 */
	};
	uint32_t before, frames;
	uint64_t began, elapsed_ns;

	if (gPanelMode != 120) {
		return true;
	}
	haotian_panel_timing_snapshot("before DCS");
	haotian_panel_rate_sample("before DCS");
	if (!haotian_panel_exit_mafr()) { return false; }
	for (unsigned i = 0; i < sizeof(packets) / sizeof(packets[0]); i++) {
		struct dcs_regs b, a;
		dcs_snap(&b);
		const char *why = dcs_send(&packets[i], 1, 4);
		dcs_snap(&a);
		if (why == NULL) {
			why = dcs_problem(&b, &a);
		}
		if (why != NULL) {
			IOLog("MiniIOMobileFramebuffer: panel mode 120: packet %u failed: %s\n", i, why);
			return false;
		}
		IODelay(100);
	}
	IOSleep(20);
	before = dcs_frames();
	began = mach_absolute_time();
	IOSleep(100);
	frames = dcs_frames() - before;
	absolutetime_to_nanoseconds(mach_absolute_time() - began, &elapsed_ns);
	IOLog("MiniIOMobileFramebuffer: panel mode 120: DCS 6d00 sequence sent; INTF1 frames +%u in %llu us\n",
		frames, elapsed_ns / NSEC_PER_USEC);
	haotian_panel_timing_snapshot("after DCS");
	haotian_panel_rate_sample("after DCS");
	if (elapsed_ns != 0) {
		IOLog("MiniIOMobileFramebuffer: haotian measured INTF1 rate %llu millihertz (target 120000)\n",
		    (uint64_t)frames * 1000000000000ULL / elapsed_ns);
	}
	if (frames == 0) {
		IOLog("MiniIOMobileFramebuffer: panel mode 120: INTF1 frames stopped\n");
		return false;
	}
	return true;
}
