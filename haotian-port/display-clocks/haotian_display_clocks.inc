/* SM8750 display clock offsets from dispcc-sm8750.c, clk-rcg2.c and
 * dsi_phy_7nm.xml. Haotian FDT gives the DSI0 PHY and PLL bases. */
static TUNABLE(uint32_t, gHaotianDisplayClocks, "fb_haotian_clock_trace", 0);
static vm_offset_t haotian_dispcc;

static uint32_t
haotian_clock_read(vm_offset_t base, uint32_t offset)
{
    return *(volatile uint32_t *)(base + offset);
}

static void
haotian_clock_snapshot(const char *phase)
{
    if (gHaotianDisplayClocks != 1 || haotian_dispcc == 0) {
        return;
    }
    const vm_offset_t cc = haotian_dispcc;
    if (!(haotian_clock_read(cc, 0x9000) & (1u << 31))) {
        IOLog("MiniIOMobileFramebuffer: haotian clocks %s skipped: MDSS domain off\n", phase);
        return;
    }

    const uint32_t byte_branch = haotian_clock_read(cc, 0x8034);
    const uint32_t pixel_branch = haotian_clock_read(cc, 0x8004);
    const uint32_t byte_cfg = haotian_clock_read(cc, 0x8184);
    const uint32_t pixel_cfg = haotian_clock_read(cc, 0x810c);
    IOLog("MiniIOMobileFramebuffer: haotian clocks %s DISPCC byte_cbcr=%08x byte_cfg=%08x "
        "byte_intf_div=%08x pixel_cbcr=%08x pixel_cfg=%08x pixel_m=%08x pixel_n=%08x "
        "pixel_d=%08x vsync_cfg=%08x\n", phase, byte_branch, byte_cfg,
        haotian_clock_read(cc, 0x8198), pixel_branch, pixel_cfg,
        haotian_clock_read(cc, 0x8110), haotian_clock_read(cc, 0x8114),
        haotian_clock_read(cc, 0x8118), haotian_clock_read(cc, 0x816c));

    /* Only sample PHY0 when its byte and pixel branches are running and
     * select the expected DSI0 PLL outputs. */
    const uint32_t branch_mask = (1u << 31) | 1u;
    if ((byte_branch & branch_mask) != 1 || (pixel_branch & branch_mask) != 1 ||
        ((byte_cfg >> 8) & 7) != 2 || ((pixel_cfg >> 8) & 7) != 1) {
        IOLog("MiniIOMobileFramebuffer: haotian clocks %s skipped PHY0: branch or source mismatch\n", phase);
        return;
    }
    static vm_offset_t phy;
    if (phy == 0) {
        phy = ml_io_map(0x0ae95000UL, 0x1000);
    }
    if (phy == 0 || !(haotian_clock_read(phy, 0x03c) & 1)) {
        IOLog("MiniIOMobileFramebuffer: haotian clocks %s skipped PLL: PHY map or PLL enable\n", phase);
        return;
    }

    const vm_offset_t pll = phy + 0x500;
    const uint32_t status = haotian_clock_read(pll, 0x1b0);
    if (!(status & 1)) {
        IOLog("MiniIOMobileFramebuffer: haotian clocks %s skipped PLL: unlocked status=%08x\n", phase, status);
        return;
    }
    IOLog("MiniIOMobileFramebuffer: haotian clocks %s PHY0 cfg0=%08x cfg1=%08x pll_status=%08x "
        "decimal=%08x frac_low=%08x frac_mid=%08x frac_high=%08x outdiv=%08x\n",
        phase, haotian_clock_read(phy, 0x010), haotian_clock_read(phy, 0x014), status,
        haotian_clock_read(pll, 0x0e0), haotian_clock_read(pll, 0x0e4),
        haotian_clock_read(pll, 0x0e8), haotian_clock_read(pll, 0x0ec), haotian_clock_read(pll, 0x154));
}
