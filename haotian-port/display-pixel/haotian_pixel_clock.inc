/* Haotian DSI0, vendor PHY v7.2 and SM8750 DISPCC pixel RCG. */

enum {
    HAOTIAN_PIXEL_CBCR = 0x8004,
    HAOTIAN_PIXEL_CMD = 0x8108,
    HAOTIAN_PIXEL_CFG = 0x810c,
    HAOTIAN_PIXEL_M = 0x8110,
    HAOTIAN_PIXEL_N = 0x8114,
    HAOTIAN_PIXEL_D = 0x8118,
    HAOTIAN_PHY_CFG0 = 0x010,
    HAOTIAN_PHY_CFG1 = 0x014,
    HAOTIAN_INTF_VSYNC = 0x288,
    HAOTIAN_INTF_AUTO_CONFIG = 0x2b4,
    HAOTIAN_INTF_AUTO_STATUS = 0x2c0,
};

struct haotian_pixel_config {
    uint32_t phy0, phy1;
    uint32_t cfg, m, n, d;
};

static void
haotian_pixel_write(vm_offset_t base, uint32_t offset, uint32_t value)
{
    *(volatile uint32_t *)(base + offset) = value;
    __builtin_arm_dsb(0xf);
}

static bool
haotian_pixel_wait(vm_offset_t base, uint32_t offset, uint32_t mask, uint32_t want)
{
    for (unsigned i = 0; i < 500; i++) {
        if ((haotian_clock_read(base, offset) & mask) == want) {
            return true;
        }
        IODelay(1);
    }
    return false;
}

static bool
haotian_pixel_program(vm_offset_t cc, vm_offset_t phy, const haotian_pixel_config &config)
{
    haotian_pixel_write(phy, HAOTIAN_PHY_CFG0, config.phy0);
    haotian_pixel_write(phy, HAOTIAN_PHY_CFG1, config.phy1);
    haotian_pixel_write(cc, HAOTIAN_PIXEL_M, config.m);
    haotian_pixel_write(cc, HAOTIAN_PIXEL_N, config.n);
    haotian_pixel_write(cc, HAOTIAN_PIXEL_D, config.d);
    haotian_pixel_write(cc, HAOTIAN_PIXEL_CFG, config.cfg);
    haotian_pixel_write(cc, HAOTIAN_PIXEL_CMD, haotian_clock_read(cc, HAOTIAN_PIXEL_CMD) | 1u);
    return haotian_pixel_wait(cc, HAOTIAN_PIXEL_CMD, 1u, 0) &&
        haotian_clock_read(phy, HAOTIAN_PHY_CFG0) == config.phy0 &&
        haotian_clock_read(phy, HAOTIAN_PHY_CFG1) == config.phy1 &&
        haotian_clock_read(cc, HAOTIAN_PIXEL_CFG) == config.cfg &&
        haotian_clock_read(cc, HAOTIAN_PIXEL_M) == config.m &&
        haotian_clock_read(cc, HAOTIAN_PIXEL_N) == config.n &&
        haotian_clock_read(cc, HAOTIAN_PIXEL_D) == config.d;
}

static bool
haotian_pixel_transfer_idle(void)
{
    for (unsigned i = 0; i < 25; i++) {
        if (!(dcs_rd(DSI_STATUS) & 5u) &&
            !(flip_rd(FLIP_INTF(1) + HAOTIAN_INTF_AUTO_STATUS) & 1u)) {
            return true;
        }
        IOSleep(1);
    }
    return false;
}

enum class haotian_pixel_result { applied, skipped_or_rolled_back, failed };

static haotian_pixel_result
haotian_pixel_switch(vm_offset_t cc, vm_offset_t phy, uint32_t branch,
    const haotian_pixel_config &target, const haotian_pixel_config &fallback)
{
    const uint32_t intf = FLIP_INTF(1);
    const uint32_t halted = 1u << 31;
    const uint32_t vsync = flip_rd(intf + HAOTIAN_INTF_VSYNC);
    const uint32_t autorefresh = flip_rd(intf + HAOTIAN_INTF_AUTO_CONFIG);
    /* Stop new frame triggers, then let any outstanding transfer complete. */
    flip_wr(intf + HAOTIAN_INTF_VSYNC, vsync & ~(1u << 20));
    flip_wr(intf + HAOTIAN_INTF_AUTO_CONFIG, autorefresh & ~halted);
    bool success = false;
    bool restored = true;
    if (haotian_pixel_transfer_idle()) {
        haotian_pixel_write(cc, HAOTIAN_PIXEL_CBCR, branch & ~1u);
        if (haotian_pixel_wait(cc, HAOTIAN_PIXEL_CBCR, halted, halted)) {
            success = haotian_pixel_program(cc, phy, target);
            if (!success) {
                restored = haotian_pixel_program(cc, phy, fallback);
            }
        }
        haotian_pixel_write(cc, HAOTIAN_PIXEL_CBCR, branch);
        if (!haotian_pixel_wait(cc, HAOTIAN_PIXEL_CBCR, halted, 0)) {
            restored = false;
            success = false;
        }
    }
    if (restored) {
        flip_wr(intf + HAOTIAN_INTF_AUTO_CONFIG, autorefresh);
        flip_wr(intf + HAOTIAN_INTF_VSYNC, vsync);
    }
    if (success) {
        return haotian_pixel_result::applied;
    }
    return restored ? haotian_pixel_result::skipped_or_rolled_back : haotian_pixel_result::failed;
}

static struct {
    vm_offset_t phy;
    uint32_t branch;
    haotian_pixel_config original, stock;
} haotian_pixel_restore;

static void
haotian_restore_stock_pixel_experiment(void)
{
    if (haotian_pixel_restore.phy == 0) {
        return;
    }
    const auto outcome = haotian_pixel_switch(haotian_dispcc, haotian_pixel_restore.phy,
        haotian_pixel_restore.branch, haotian_pixel_restore.original, haotian_pixel_restore.stock);
    IOLog("MiniIOMobileFramebuffer: haotian pixel clock after stopped frames: %s\n",
        outcome == haotian_pixel_result::applied ? "inherited divider restored" : "rollback failed");
    haotian_pixel_restore.phy = 0;
}

static bool
haotian_apply_stock_pixel_clock(void)
{
    if (gHaotianStockPixelClock != 1 || gPanelHaotianConfirmed != 1) {
        return true;
    }
    const vm_offset_t cc = haotian_dispcc;
    const uint32_t halted = 1u << 31;
    unsigned ctl;
    if (cc == 0 || !(haotian_clock_read(cc, 0x9000) & halted) ||
        !haotian_panel_find_ctl(&ctl) || ctl != 0 ||
        flip_rd(FLIP_CTL(ctl) + FLIP_CTL_FLUSH) != 0 ||
        flip_rd(FLIP_CTL(ctl) + FLIP_CTL_START) != 0) {
        IOLog("MiniIOMobileFramebuffer: haotian pixel clock skipped: unexpected CTL or MDSS domain\n");
        return true;
    }

    const uint32_t branch = haotian_clock_read(cc, HAOTIAN_PIXEL_CBCR);
    const uint32_t byte = haotian_clock_read(cc, 0x8034);
    if (branch != 0x08000001 || byte != 0x08000001 ||
        haotian_clock_read(cc, 0x8184) != 0x00100201 ||
        (haotian_clock_read(cc, HAOTIAN_PIXEL_CMD) & 0xf1u)) {
        IOLog("MiniIOMobileFramebuffer: haotian pixel clock skipped: unexpected branch or pending update\n");
        return true;
    }

    const vm_offset_t phy = ml_io_map(0x0ae95000UL, 0x1000);
    if (phy == 0 || (haotian_clock_read(phy, 0x03c) & 1u) == 0 ||
        !(haotian_clock_read(phy + 0x500, 0x1b0) & 1u) ||
        haotian_clock_read(phy + 0x500, 0x154) != 0 ||
        haotian_clock_read(phy + 0x500, 0x0e0) != 0x21) {
        IOLog("MiniIOMobileFramebuffer: haotian pixel clock skipped: unexpected PLL\n");
        return true;
    }
    const haotian_pixel_config original = {
        haotian_clock_read(phy, HAOTIAN_PHY_CFG0), haotian_clock_read(phy, HAOTIAN_PHY_CFG1),
        haotian_clock_read(cc, HAOTIAN_PIXEL_CFG), haotian_clock_read(cc, HAOTIAN_PIXEL_M),
        haotian_clock_read(cc, HAOTIAN_PIXEL_N), haotian_clock_read(cc, HAOTIAN_PIXEL_D),
    };
    if (original.phy0 != 0x31 || original.phy1 != 0x31 || original.cfg != 0x00100100 ||
        original.m != 0 || original.n != 0 || original.d != 0) {
        IOLog("MiniIOMobileFramebuffer: haotian pixel clock skipped: unexpected inherited divider\n");
        return true;
    }
    const haotian_pixel_config stock = {
        0x51, original.phy1 & ~3u, (original.cfg & ~(3u << 12)) | (2u << 12), 2, 0xfe, 0xfd,
    };

    const auto outcome = haotian_pixel_switch(cc, phy, branch, stock, original);
    if (outcome == haotian_pixel_result::applied) {
        haotian_pixel_restore = {phy, branch, original, stock};
    }
    IOLog("MiniIOMobileFramebuffer: haotian pixel clock %s\n",
        outcome == haotian_pixel_result::applied ? "stock divider applied" :
        (outcome == haotian_pixel_result::skipped_or_rolled_back ? "kept inherited divider" : "restore failed"));
    return outcome != haotian_pixel_result::failed;
}
