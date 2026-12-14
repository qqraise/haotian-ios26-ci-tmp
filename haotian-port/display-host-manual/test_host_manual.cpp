// Behavioral simulation of the opt-in probe's boundaries and restoration.
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <map>
#include <string>
#include <vector>
using uint32_t = unsigned int;
using uint64_t = unsigned long long;
#define TUNABLE(type, name, key, initial) type name = initial
#define FLIP_MDP 0x1000u
#define FLIP_CTL(n) (0x16000u + 0x1000u * (n))
#define FLIP_INTF(n) (0x35000u + 0x1000u * (n))
#define FLIP_CTL_START 0x1cu
#define FLIP_CTL_FLUSH 0x18u
#define FLIP_CTL_INTF_ACTIVE 0xf4u
#define FLIP_CTL_FETCH_ACTIVE 0xfcu
#define FLIP_CTL_FLUSH_CTL (1u << 17)
#define DSI_STATUS 8u
#define DSI_HW_VERSION 0u
#define DSI_CTRL 4u
static unsigned gPanelHaotianConfirmed = 1, gPanelMode = 120, gFlip = 2;
static struct { bool ready; } flip;
static std::map<uint32_t, uint32_t> regs;
static uint64_t now_ns;
static uint32_t ac, a4, hardware_starts;
static bool stuck_busy, stuck_auto, unique_ctl;
static unsigned register_writes;
static std::vector<uint64_t> completions;
static std::string logs;

static void advance(uint64_t delta) {
    const uint64_t old = now_ns;
    now_ns += delta;
    if ((regs[FLIP_INTF(1) + 0x2b4] & 0x80000000u) &&
        (regs[FLIP_INTF(1) + 0x288] & (1u << 20))) {
        const uint32_t frames = (uint32_t) (now_ns / 16666666ULL - old / 16666666ULL);
        ac += frames; a4 += frames;
    }
    for (auto it = completions.begin(); it != completions.end();) {
        if (*it <= now_ns) { ac++; a4++; it = completions.erase(it); }
        else { ++it; }
    }
}
static uint64_t mach_absolute_time() { return now_ns; }
static void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out = t; }
static void IODelay(unsigned us) { advance((uint64_t) us * 1000); }
static void IOSleep(unsigned ms) { advance((uint64_t) ms * 1000000); }
static void IOLog(const char *format, ...) {
    char buffer[1600]; va_list args; va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args); va_end(args); logs += buffer;
}
static uint32_t flip_rd(uint32_t off) {
    if (off == FLIP_INTF(1) + 0xac) return ac;
    if (off == FLIP_INTF(1) + 0xa4) return a4;
    if (off == FLIP_INTF(1) + 0x2b0) return stuck_busy ? 1600 : 3200;
    if (off == FLIP_MDP + 0x34c) {
        return (stuck_auto || (regs[FLIP_INTF(1) + 0x2b4] & 0x80000000u)) ? 0x80 : 0;
    }
    return regs[off];
}
static void flip_wr(uint32_t off, uint32_t value) {
    register_writes++;
    regs[off] = value;
    if (off == FLIP_CTL(0) + FLIP_CTL_START && value == 1) {
        hardware_starts++;
        completions.push_back(now_ns + 1000000ULL);
        regs[off] = 0;
        regs[FLIP_CTL(0) + FLIP_CTL_FLUSH] = 0;
    }
}
static uint32_t dcs_rd(uint32_t off) {
    if (off == DSI_STATUS) return stuck_busy ? 4 : 0;
    if (off == DSI_HW_VERSION) return 0x20090000;
    if (off == DSI_CTRL) return 5;
    return 0;
}
static uint32_t dcs_frames() { return ac; }
static bool haotian_panel_timestamp(uint64_t *out) {
    *out = (now_ns / 8333333ULL) * 159422ULL + 100;
    return true;
}
static bool haotian_panel_find_ctl(unsigned *ctl) { *ctl = 0; return unique_ctl; }

#include "../display-host-ab/haotian_host_trigger.inc"
#include "haotian_host_manual.inc"

static void reset() {
    regs.clear(); now_ns = 0; ac = a4 = 0; hardware_starts = 0;
    stuck_busy = stuck_auto = false; unique_ctl = true; register_writes = 0;
    completions.clear(); logs.clear(); flip.ready = false;
    gHaotianHostManual = 0; gHaotianHostManualActive = false;
    gHaotianHostAB = 1; gHaotianHostABState = HOST_AB_NOT_RUN;
    gPanelHaotianConfirmed = 1; gPanelMode = 120; gFlip = 2;
    regs[FLIP_CTL(0) + FLIP_CTL_INTF_ACTIVE] = 2;
    regs[FLIP_CTL(0) + FLIP_CTL_FETCH_ACTIVE] = 0x30000;
    regs[FLIP_INTF(1) + HAB_AUTO] = 0x80000001;
    regs[FLIP_INTF(1) + HAB_VSYNC] = 0x00180031;
    regs[FLIP_INTF(1) + 0x284] = 9;
    regs[FLIP_INTF(1) + HAB_START_POS] = 3200;
    regs[FLIP_INTF(1) + HAB_WRITE_COUNT] = 0xc85;
    regs[FLIP_INTF(1) + HAB_WRITE_EXT] = 0;
    regs[HAB_PERIPH_MUX] = 0x1234;
    regs[HAB_DSPP_MUX] = 0x5678;
}
static void expect_trigger_configuration_restored() {
    assert(regs[FLIP_INTF(1) + HAB_AUTO] == 0x80000001);
    assert(regs[FLIP_INTF(1) + HAB_VSYNC] == 0x00180031);
    assert(regs[FLIP_INTF(1) + HAB_WRITE_COUNT] == 0xc85);
    assert(regs[FLIP_INTF(1) + HAB_WRITE_EXT] == 0);
    assert(regs[HAB_PERIPH_MUX] == 0x1234);
    assert(regs[HAB_DSPP_MUX] == 0x5678);
}

int main() {
    reset(); gHaotianHostAB = 0;
    assert(haotian_host_trigger_ab());
    assert(register_writes == 0 && now_ns == 0 && logs.empty());

    reset(); unique_ctl = false;
    assert(haotian_host_trigger_ab());
    assert(register_writes == 0 && gHaotianHostABState == HOST_AB_SKIPPED);

    reset(); flip.ready = true;
    assert(haotian_host_trigger_ab());
    assert(register_writes == 0 && hardware_starts == 0);

    reset(); regs[FLIP_INTF(1) + HAB_AUTO] = 0;
    assert(haotian_host_trigger_ab());
    assert(register_writes == 0 && gHaotianHostABState == HOST_AB_SKIPPED);

    reset();
    assert(haotian_host_trigger_ab());
    assert(gHaotianHostABState == HOST_AB_RESTORED);
    assert(hardware_starts >= 239 && hardware_starts <= 241);
    assert(logs.find("result valid=1") != std::string::npos);
    const size_t rate_at = logs.find("manual_millihz=");
    unsigned manual_rate = 0;
    assert(rate_at != std::string::npos);
    assert(sscanf(logs.c_str() + rate_at, "manual_millihz=%u", &manual_rate) == 1);
    assert(manual_rate >= 118000 && manual_rate <= 121000);
    expect_trigger_configuration_restored();

    reset(); ac = a4 = 0xfffffff0u;
    assert(haotian_host_trigger_ab());
    assert(logs.find("result valid=1") != std::string::npos);
    expect_trigger_configuration_restored();

    reset(); stuck_busy = true;
    assert(!haotian_host_trigger_ab());
    assert(gHaotianHostABState == HOST_AB_RESTORE_FAILED && hardware_starts == 0);
    assert(now_ns < 4400000000ULL);
    assert(logs.find("result valid=0") != std::string::npos);
    expect_trigger_configuration_restored();

    reset(); stuck_auto = true;
    assert(haotian_host_trigger_ab());
    assert(hardware_starts == 0 && now_ns < 4300000000ULL);
    assert(logs.find("disable_failed stage=autorefresh_status") != std::string::npos);
    assert(logs.find("result valid=0") != std::string::npos);
    expect_trigger_configuration_restored();
    reset(); gHaotianHostAB = 0;
    assert(haotian_host_manual_prepare());
    assert(register_writes == 0 && !gHaotianHostManualActive);

    reset(); gHaotianHostManual = 1; // A/B and persistent manual cannot coexist.
    assert(!haotian_host_manual_prepare());
    assert(register_writes == 0);

    reset(); gHaotianHostAB = 0; gHaotianHostManual = 1;
    unique_ctl = false;
    assert(!haotian_host_manual_prepare());
    assert(register_writes == 0);

    reset(); gHaotianHostAB = 0; gHaotianHostManual = 1;
    assert(haotian_host_manual_prepare());
    assert(gHaotianHostManualActive && !(regs[FLIP_INTF(1) + HAB_AUTO] & 0x80000000u));
    assert(regs[FLIP_INTF(1) + HAB_VSYNC] == 0x00180031);
    assert(now_ns < 1000000ULL && hardware_starts == 0); // No diagnostic sampling loop.
    for (unsigned i = 0; i < 250; i++) {
        flip_wr(FLIP_CTL(0) + FLIP_CTL_FLUSH, 0x20003);
        flip_wr(FLIP_CTL(0) + FLIP_CTL_START, 1);
        haotian_host_manual_note(i % 2);
        IODelay(8333);
    }
    assert(hardware_starts == 250 && gHaotianHostManualChanges == 249);
    assert(logs.find("HOST_MANUAL present_window") != std::string::npos);
    haotian_host_manual_abort();
    assert(!gHaotianHostManualActive);
    expect_trigger_configuration_restored();

    reset(); gHaotianHostAB = 0; gHaotianHostManual = 1; stuck_busy = true;
    assert(!haotian_host_manual_prepare());
    assert(!gHaotianHostManualActive && hardware_starts == 0 && now_ns < 150000000ULL);
    expect_trigger_configuration_restored();
    puts("13 behavioral cases passed: A/B, manual presentation, guards, bounded failure rollback.");
}
