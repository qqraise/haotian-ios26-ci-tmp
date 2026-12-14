/* Opt-in production path derived from the 60.471/119.998/60.490 Hz A/B.
 * The presenter supplies CTL_START for every submitted buffer. No busy loop,
 * clock change, panel command change, or repeated diagnostic A/B is used.
 */
static TUNABLE(uint32_t, gHaotianHostManual, "fb_host_manual", 0);
static bool gHaotianHostManualActive;
static haotian_host_saved gHaotianHostManualSaved;
static uint32_t gHaotianHostManualStarts, gHaotianHostManualChanges;
static uint32_t gHaotianHostManualAC, gHaotianHostManualLastStarts;
static uint64_t gHaotianHostManualBegan;
static int gHaotianHostManualBuffer = -1;

static bool
haotian_host_manual_prepare(void)
{
    if (gHaotianHostManual != 1) { return true; }
    unsigned ctl;
    const uint32_t intf = FLIP_INTF(1);
    uint64_t timestamp;
    if (gHaotianHostAB != 0 || gPanelHaotianConfirmed != 1 || gPanelMode != 120 || gFlip != 2 ||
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
        IOLog("HOST_MANUAL rejected preconditions auto=%08x vsync=%08x\n",
            flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_VSYNC));
        return false;
    }
    gHaotianHostManualSaved = {ctl, flip_rd(intf + HAB_VSYNC), flip_rd(intf + HAB_AUTO),
        flip_rd(intf + HAB_WRITE_COUNT), flip_rd(intf + HAB_WRITE_EXT)};
    if (!haotian_host_disable(gHaotianHostManualSaved)) {
        const bool restored = haotian_host_restore(gHaotianHostManualSaved);
        IOLog("HOST_MANUAL rejected disable_failed restored=%u\n", restored);
        return false;
    }
    gHaotianHostManualActive = true;
    gHaotianHostManualStarts = gHaotianHostManualChanges = gHaotianHostManualLastStarts = 0;
    gHaotianHostManualBuffer = -1;
    gHaotianHostManualAC = dcs_frames();
    gHaotianHostManualBegan = mach_absolute_time();
    IOLog("HOST_MANUAL enabled ctl=%u intf=1 auto=%08x vsync=%08x posted_start_per_present=1\n",
        ctl, flip_rd(intf + HAB_AUTO), flip_rd(intf + HAB_VSYNC));
    return true;
}

static void
haotian_host_manual_abort(void)
{
    if (!gHaotianHostManualActive) { return; }
    gHaotianHostManualActive = false;
    const bool restored = haotian_host_restore(gHaotianHostManualSaved);
    IOLog("HOST_MANUAL initialization_failed restored=%u\n", restored);
}

/* Called by the existing presenter, after its flush + posted start. DSI busy
 * alone does not discard a present. CTL pending work is serialized by flip_taken.
 * Counters describe submitted buffers and interface completions separately.
 */
static void
haotian_host_manual_note(int which)
{
    if (!gHaotianHostManualActive) { return; }
    gHaotianHostManualStarts++;
    if (gHaotianHostManualBuffer >= 0 && which != gHaotianHostManualBuffer) {
        gHaotianHostManualChanges++;
    }
    gHaotianHostManualBuffer = which;
    const uint64_t elapsed = haotian_host_ns(gHaotianHostManualBegan);
    if (elapsed >= 2000000000ULL) {
        const uint32_t ac = dcs_frames();
        const uint32_t submitted = gHaotianHostManualStarts - gHaotianHostManualLastStarts;
        IOLog("HOST_MANUAL present_window elapsed_ns=%llu submitted=%u completed=%u "
            "rate_millihz=%u buffer_changes_total=%u auto=%08x\n", elapsed, submitted,
            ac - gHaotianHostManualAC,
            (uint32_t) ((uint64_t) (ac - gHaotianHostManualAC) * 1000000000000ULL / elapsed),
            gHaotianHostManualChanges, flip_rd(FLIP_INTF(1) + HAB_AUTO));
        gHaotianHostManualAC = ac;
        gHaotianHostManualLastStarts = gHaotianHostManualStarts;
        gHaotianHostManualBegan = mach_absolute_time();
    }
}
