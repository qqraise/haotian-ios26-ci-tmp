"""Host-side static checks for the haotian sensor-wifi kernel overlay.

Run from the repository root: python3 haotian-port/sensor-wifi/test_apply_kernel.py
No kernel tree or device is needed; the checks exercise every source transform and its
idempotence against the exact upstream anchors.
"""
import importlib.util
from pathlib import Path
import tempfile
import subprocess
import shutil
import unittest


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("sensor_wifi_apply", HERE / "apply_kernel.py")
apply_kernel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_kernel)


MHI_PCIE = """\
/* the endpoint the device tree expects (wlan_kiwi, line 1005: supported-ids <0x1107>) */
#define WCN_VENDOR                0x17cb
#define WCN7850_DEVICE            0x1107

#if 0
\tprintf("pcie: the endpoint answers %#06x:%#06x, class %#08x revision %#x; the device tree expects %#06x:%#06x\\n",
\t    ep_vendor, ep_device, ep_conf(0x08) >> 8, ep_conf(0x08) & 0xff, WCN_VENDOR, WCN7850_DEVICE);
\t\t\tprintf("pcie: vendor %04x is Qualcomm; device %#x is %s\\n", ep_vendor, ep_device,
\t\t\t    ep_device == WCN7850_DEVICE ? "exactly the WCN7850 of the device tree" :
\t\t\t    "some other Qualcomm function of this card family");
\t\tif (power && ep_alive && (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {
\t    ep_vendor != WCN_VENDOR || ep_device != WCN7850_DEVICE) {
\t    ep_vendor != WCN_VENDOR || ep_device != WCN7850_DEVICE ||
\tif (steps >= 7 && power && ep_alive && ep_device == WCN7850_DEVICE) {
#endif

bool
mhi_pcie_radio_registers(uint64_t *pa, uint64_t *size)
{
\t*pa = radio_card.bar0;
\t*size = BAR0_SIZE;
\treturn mhi_pcie_radio();
}

const uint8_t *
mhi_pcie_radio_file(const char *name, uint64_t *size)
{
\tstatic char board[32] = "bdwlan.elf";
\tconst char *last = strrchr(name, '/'), *file = NULL;
\tuint32_t firmware = 0;
\tint disk = 0;

\tlast = last == NULL ? name : last + 1;
\tif (strcmp(last, "board.bin") == 0) {
\t\t(void)PE_parse_boot_argn("pcie_bdf", board, sizeof(board));
\t\tfile = board;
\t} else if (strcmp(last, "regdb.bin") == 0) {
\t\tfile = "regdb.bin";
\t} else if (strcmp(last, "m3.bin") == 0) {
\t\t(void)PE_parse_boot_argn("pcie_fw", &firmware, sizeof(firmware));
\t\tfile = firmware == 3 ? "lfw-m3.bin" : "phy_ucode20.elf";
\t}
\tprintf("pcie: the driver asks for %s: %s\\n", last, file == NULL ? "not there" : file);
\treturn file == NULL ? NULL : annibale_image_file("fw", file, size, &disk);
}
"""

SSC = """\
\nssc_handle_std_sensor_event(void *a, void *b)
{
\twhile (r.pos < r.len) {
\t\tif (!pb_get_varint(&r, &plen) || plen > r.len - r.pos) break;
\t\tif (!copy_axes()) break;
\t}
\tif (n == 0) {
\t\treturn;
\t}
}
"""

MHI_FW = """\
#define WINDOW_REG 0x310c
static uint32_t
card_rd(uint32_t off)
{
 wr(bar + WINDOW_REG, off); (void)rd(bar + WINDOW_REG); return 0;
}
static void card_wr(uint32_t off, uint32_t value)
{
 wr(bar + WINDOW_REG, value); (void)rd(bar + WINDOW_REG);
}
\tcard_wr(GCC_PCIE_HOT_RST, card_rd(GCC_PCIE_HOT_RST) | 0x10);
\timage = annibale_image_file("fw", names[which], &disk_size, &disk);
\tprintf("pcie: step 7: SoC version %#llx (major %llu minor %llu): %s, %llu bytes from md%d\\n", soc_version,
\t    (soc_version >> 8) & 0xf, (soc_version >> 4) & 0xf, names[which], disk_size, disk);
"""

MHI_POWER = """\
static const struct supply {
\tconst char *name, *what;
\tuint32_t mv, min_uv, max_uv;
\tbool ldo;
} supplies[] = {
\t{ "ldof1", "PHY vdda-phy (L1F)", 880, 880000, 920000, true },
\t{ "ldog3", "PHY vdda-pll (L3G)", 1200, 1200000, 1256000, true },
\t{ "ldof3", "card vdd-wlan-io (L3F)", 1800, 1800000, 1800000, true },
\t{ "ldof2", "card vdd-wlan-io12 (L2F)", 1200, 1200000, 1200000, true },
\t{ "ldok6", "card vdd-wlan-ant-share (L6K)", 1800, 1800000, 1800000, true },
\t{ "smpf5", "card vdd-wlan (S5F)", 954, 932000, 1000000, false },
\t{ "smpd4", "card vdd-wlan-aon (S4D)", 976, 976000, 1036000, false },
\t{ "smpd1", "card vdd-wlan-dig (S1D)", 976, 916000, 1100000, false },
\t{ "smpg3", "card vdd-wlan-rfa1 (S3G)", 1866, 1864000, 2000000, false },
\t{ "smpi7", "card vdd-wlan-rfa2 (S7I)", 1316, 1316000, 1340000, false },
};

\tfor (unsigned i = 0; i < sizeof(supplies) / sizeof(supplies[0]); i++) {
\t\tfound[i] = rpmh_address(supplies[i].name);

\t\tuint32_t data[3] = { s->mv, 1, VRM_MODE_LDO_HPM };

\t\tif (s->mv * 1000 < s->min_uv || s->mv * 1000 > s->max_uv) {
\t\t\tprintf("pcie: power: %u mV for %s is outside %u-%u uV; refused\\n", s->mv, s->name, s->min_uv, s->max_uv);

static vm_offset_t aoss, ipcc;

\tuint32_t box = aop_open(), taken = 0;

\tfor (unsigned m = 0; box != 0 && m < sizeof(pdc_messages) / sizeof(pdc_messages[0]); m++) {
\t\tuint32_t words[QMP_MESSAGE / 4] = { 0 };

\t\tstrlcpy((char *)words, pdc_messages[m], sizeof(words));

\t\t\tprintf("%s", rd(aoss + box), pdc_messages[m]);

\tprintf("pcie: power: AOP took %u of the %u WLAN PDC messages\\n", taken,
\t    (unsigned)(sizeof(pdc_messages) / sizeof(pdc_messages[0])));
"""

MHI_WLFW = """\
\timage = annibale_image_file("fw", "phy_ucode20.elf", &size, &disk);
\tcopy = image != NULL && size != 0 ? mhi_pcie_dma_alloc(size, &m3.addr) : NULL;
\tif (copy == NULL) {
\t\tprintf("pcie: step 9: no fw/phy_ucode20.elf, or no memory for it (%llu bytes)\\n", size);
\t\treturn false;
\t}
\tmemcpy(copy, image, (size_t)size);
\tm3.size = (uint32_t)size;
\tprintf("pcie: step 9: M3 image fw/phy_ucode20.elf, %llu bytes at %#llx\\n", size, m3.addr);
"""

ANNIBALE_LX = """\
int
lx_os_radio_registers(unsigned long long *physical, unsigned long *size)
{
\tuint64_t pa, length;

\tif (!mhi_pcie_radio_registers(&pa, &length)) {
\t\treturn ENXIO;
\t}
\t*physical = pa;
\t*size = (unsigned long)length;
\treturn 0;
}
"""

LX_HEADER = """\
/* where a radio on PCIe has its registers (BAR0): 0, or an errno (ENXIO: there is none) */
int\t lx_os_radio_registers(unsigned long long *physical, unsigned long *size);
"""

MHI_PRIVATE = "bool mhi_pcie_radio_registers(uint64_t *pa, uint64_t *size);    /* BAR0 */\n"

LX_PCI = """\
#define WCN7850_WINDOW_REG\t0x310c
#define WCN7850_VENDOR\t\t0x17cb
#define WCN7850_DEVICE\t\t0x1107

static int probe(void)
{
\tunsigned long long physical;
\tunsigned long size;
\tstruct ath12k_base *ab;
\tu32 version;
\tint ret;

\tif ((ret = lx_os_radio_registers(&physical, &size)) != 0) {
\t\tlx_tell("lx: the kernel has no card on PCIe for the driver (%d): pcie=10 brings it up\\n", ret);
\t\treturn (ret);
\t}
\tab->id.vendor = WCN7850_VENDOR;
\tab->id.device = WCN7850_DEVICE;
\tversion = bus_read32(ab, TCSR_SOC_HW_VERSION);
\tprintf("lx: BAR0 at %#llx (%lu KiB); the chip's hardware version %#x\\n", physical, size >> 10, version);
\tab->hw_rev = ATH12K_HW_WCN7850_HW20;
}
"""


class DeviceMatrixTest(unittest.TestCase):
    def test_supported_ids(self):
        self.assertTrue(apply_kernel.is_supported_wcn_device(0x1107))
        self.assertTrue(apply_kernel.is_supported_wcn_device(0x110e))
        for other in (0x0000, 0x1106, 0x1109, 0x1112, 0xffff):
            self.assertFalse(apply_kernel.is_supported_wcn_device(other))


class TransformTest(unittest.TestCase):
    def test_mhi_pcie_family_and_firmware_fallbacks(self):
        out = apply_kernel.mhi_pcie(MHI_PCIE)
        self.assertIn("#define PEACH_DEVICE              0x110e", out)
        self.assertIn("wcn7850_family_device", out)
        self.assertIn("wcn7850_family_device(ep_device) &&", out)
        self.assertNotIn("ep_device == WCN7850_DEVICE", out)
        self.assertNotIn("ep_device != WCN7850_DEVICE", out)
        self.assertIn("mhi_pcie_radio_device", out)
        self.assertIn("return device == WCN7850_DEVICE || device == PEACH_DEVICE", out)
        self.assertIn("alt = \"bd_p81.elf\"", out)
        self.assertIn("alt = \"m3.bin\"", out)
        self.assertIn("uses fw/%s instead", out)
        self.assertEqual(out, apply_kernel.mhi_pcie(out))

    def test_mhi_pcie_upgrades_existing_k90_guard(self):
        old = MHI_PCIE.replace(
            "\t\tif (power && ep_alive && (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {\n",
            "\t\t/* The BAR/MSI setup below is specific to WCN7850. */\n"
            "\t\tif (power && ep_alive && ep_device == WCN7850_DEVICE &&\n"
            "\t\t    (ep_bar0 & ~0xfu) == 0 && (ep_bar0 & 0x7) == 4) {\n",
        )
        out = apply_kernel.mhi_pcie(old)
        self.assertIn("wcn7850_family_device(ep_device) &&", out)
        self.assertNotIn("ep_device == WCN7850_DEVICE", out)

    def test_other_transforms(self):
        ssc_out = apply_kernel.ssc(SSC)
        self.assertIn("plen % 4u != 0) return;", ssc_out)
        self.assertEqual(ssc_out, apply_kernel.ssc(ssc_out))
        self.assertIn("fw/%s absent; using", apply_kernel.mhi_fw(MHI_FW))
        self.assertIn("which = fallback", apply_kernel.mhi_fw(MHI_FW))
        self.assertIn('mhi_pcie_radio_file("m3.bin"', apply_kernel.mhi_wlfw(MHI_WLFW))
        self.assertIn("mhi_pcie_radio_device", apply_kernel.mhi_private(MHI_PRIVATE))
        self.assertIn("lx_os_radio_device", apply_kernel.annibale_lx(ANNIBALE_LX))
        self.assertIn("unsigned lx_os_radio_device(void);", apply_kernel.lx_header(LX_HEADER))
        lx_out = apply_kernel.lx_pci(LX_PCI)
        self.assertIn("#define PEACH_DEVICE\t\t0x110e", lx_out)
        self.assertIn("device_id = lx_os_radio_device();", lx_out)
        self.assertIn("ab->id.device = device_id;", lx_out)
        self.assertNotIn("ab->id.device = WCN7850_DEVICE;", lx_out)
        self.assertIn('PEACH unreadable TCSR', lx_out)
        self.assertIn("device_id == PEACH_DEVICE ? ATH12K_HW_WCN7860_HW20 : ATH12K_HW_WCN7850_HW20;", lx_out)
        earlier = lx_out.replace(
            "\t/* (ATH12K_HW_WCN7860_HW20: ath12k/patches/0004-wcn7860-peach.patch) */\n"
            "\tab->hw_rev = device_id == PEACH_DEVICE ? ATH12K_HW_WCN7860_HW20 : ATH12K_HW_WCN7850_HW20;\n",
            "\t/* The pinned ath12k (Linux 7.0.14) only has WCN7850 hw2.0; PEACH's transport\n"
            "\t   and firmware names are selected through ab->id.device and mhi_pcie_radio_file(). */\n"
            "\tab->hw_rev = ATH12K_HW_WCN7850_HW20;\n")
        self.assertNotEqual(earlier, lx_out)
        self.assertEqual(lx_out, apply_kernel.lx_pci(earlier))      # a tree with this overlay's earlier version
        self.assertEqual(lx_out, apply_kernel.lx_pci(lx_out))

    def test_full_apply_tree_is_idempotent(self):
        files = {
            "xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc": SSC,
            "xnu/files/bsd/dev/mhi/mhi_pcie.c": MHI_PCIE,
            "xnu/files/bsd/dev/mhi/mhi_pcie_private.h": MHI_PRIVATE,
            "xnu/files/bsd/dev/mhi/mhi_pcie_fw.c": MHI_FW,
            "xnu/files/bsd/dev/mhi/mhi_pcie_wlfw.c": MHI_WLFW,
            "xnu/files/bsd/dev/mhi/mhi_pcie_power.c": MHI_POWER,
            "xnu/files/bsd/dev/annibale/annibale_lx.c": ANNIBALE_LX,
            "xnu/files/bsd/sys/annibale_lx.h": LX_HEADER,
            "xnu-src/xnu-12377.121.6/bsd/dev/annibale/annibale_sensors_ssc.inc": SSC,
            "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie.c": MHI_PCIE,
            "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_private.h": MHI_PRIVATE,
            "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_fw.c": MHI_FW,
            "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_wlfw.c": MHI_WLFW,
            "xnu-src/xnu-12377.121.6/bsd/dev/mhi/mhi_pcie_power.c": MHI_POWER,
            "xnu-src/xnu-12377.121.6/bsd/dev/annibale/annibale_lx.c": ANNIBALE_LX,
            "xnu-src/xnu-12377.121.6/bsd/sys/annibale_lx.h": LX_HEADER,
            "wifi/lx/ath12k/lx_pci.c": LX_PCI,
            "wifi/lx/ath12k/patches/0003-read-cached-channel-noise.patch": "upstream's own\n",
            "tools/mk-ath12k.sh": "set -e\nVERSION=7.0.14\n",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative, contents in files.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(contents, encoding="utf-8", newline="\n")
            apply_kernel.apply_tree(root)
            first = {name: (root / name).read_bytes() for name in files}
            apply_kernel.apply_tree(root)
            second = {name: (root / name).read_bytes() for name in files}
            patches = sorted(path.name for path in (root / "wifi/lx/ath12k/patches").iterdir())
            peach = (root / "wifi/lx/ath12k/patches/0004-wcn7860-peach.patch").read_bytes()
            # another ath12k release would need the patches made again: refused, not mis-applied
            (root / "tools/mk-ath12k.sh").write_text("VERSION=7.1.0\n")
            with self.assertRaisesRegex(ValueError, "7.0.14"):
                apply_kernel.apply_tree(root)
        self.assertEqual(first, second)
        self.assertIn(b"0x110e", first["xnu/files/bsd/dev/mhi/mhi_pcie.c"])
        self.assertIn(b"PEACH_DEVICE", first["wifi/lx/ath12k/lx_pci.c"])
        self.assertEqual(patches, ["0003-read-cached-channel-noise.patch", "0004-wcn7860-peach.patch",
                                   "0005-single-pdev-regulatory.patch"])
        self.assertEqual(peach, (HERE / "ath12k/0004-wcn7860-peach.patch").read_bytes())
        self.assertNotIn(b"\r", peach)


class FirmwareResolverTest(unittest.TestCase):
    def test_actual_peach_probe_diagnostics_are_read_only_and_failure_only(self):
        cc = shutil.which('clang') or shutil.which('cc')
        if cc is None:
            self.skipTest('C compiler unavailable')
        generated = apply_kernel.lx_probe_window_evidence(
            '\tversion = bus_read32(ab, TCSR_SOC_HW_VERSION);\n')
        harness = r'''
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
typedef uint32_t u32;
#define PEACH_DEVICE 0x110e
#define TCSR_SOC_HW_VERSION 0x1b00000u
#define WINDOW_ENABLE_BIT 0x40000000u
#define WINDOW_VALUE_MASK 0x1f80000u
#define WCN7850_WINDOW_REG 0x310cu
static unsigned char memory[0x3300];
static u32 bus_window_reg=0x3278;
static struct { unsigned char *mem; } bus = { memory };
static u32 wanted;
static unsigned reads, logs;
static char line[512];
static u32 u32_get_bits(u32 value, u32 mask) { return (value & mask) >> 19; }
static u32 bus_read32(void *ab, u32 offset) { (void)ab; assert(offset==TCSR_SOC_HW_VERSION); return wanted; }
static u32 ioread32(unsigned char *address) {
    ++reads;
    switch (address - memory) {
    case 0x3278: return 0x40000036;
    case 0: return 0x100;
    case 8: return 0xdeadbeef;
    case 0x48: return 0;
    default: assert(0); return 0;
    }
}
static void lx_tell(const char *format, ...) {
    va_list args; va_start(args, format); vsnprintf(line, sizeof(line), format, args); va_end(args); ++logs;
}
static void probe_evidence(unsigned device_id) {
    void *ab = NULL; u32 version;
'''
        main = r'''
}
int main(void) {
    wanted=~0u; probe_evidence(PEACH_DEVICE);
    assert(logs==1 && reads==4);
    assert(strstr(line, "selector_expected=0x40000036 selector_read=0x40000036"));
    assert(strstr(line, "mhi_len=0x100 mhi_ver=0xdeadbeef mhi_status=0 before_firmware_boot=1"));
    wanted=0x200; probe_evidence(PEACH_DEVICE); assert(logs==1 && reads==4);
    wanted=~0u; probe_evidence(0x1107); assert(logs==1 && reads==4);
    puts("PASS real PEACH probe evidence: known-register reads only, expected window, failure-only, K90 unchanged");
}
'''
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'probe.c'
            binary = Path(directory) / 'probe'
            source.write_text(harness + generated + main)
            subprocess.run([cc, '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', str(source), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_real_generated_c_resolves_firmware_without_overriding_bdf(self):
        # Compile and execute the actual emitted resolver, rather than checking tokens.
        cc = shutil.which("clang") or shutil.which("cc")
        if cc is None:
            self.skipTest("C compiler unavailable")
        generated = apply_kernel.mhi_pcie(MHI_PCIE)
        resolver = generated[generated.index("const uint8_t *\nmhi_pcie_radio_file"):]
        harness = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define PEACH_DEVICE 0x110e
static uint32_t ep_device, firmware;
static const char *present, *requested_bdf;
static unsigned calls;
static int PE_parse_boot_argn(const char *arg, void *out, unsigned size) {
    if (!strcmp(arg, "pcie_fw")) { memcpy(out, &firmware, size); return firmware != 0; }
    if (!strcmp(arg, "pcie_bdf") && requested_bdf) {
        snprintf(out, size, "%s", requested_bdf); return 1;
    }
    return 0;
}
static const uint8_t *annibale_image_file(const char *dir, const char *name, uint64_t *size, int *disk) {
    assert(!strcmp(dir,"fw")); (void)disk; calls++;
    if (present && !strcmp(name,present)) { *size=7; return (const uint8_t *)"present"; }
    return NULL;
}
"""
        main = r"""
int main(void) {
    uint64_t size=0;
    ep_device=PEACH_DEVICE; present="bd_p81.elf";
    assert(mhi_pcie_radio_file("ath12k/PEACH/board.bin",&size) && size==7 && calls==2);
    requested_bdf="explicit.elf"; calls=0;
    assert(!mhi_pcie_radio_file("board.bin",&size) && calls==1);
    present="explicit.elf";
    assert(mhi_pcie_radio_file("board.bin",&size));
    requested_bdf=NULL; ep_device=0x1107; present="bd_p81.elf"; calls=0;
    assert(!mhi_pcie_radio_file("board.bin",&size) && calls==1);
    present="m3.bin"; firmware=0;
    assert(mhi_pcie_radio_file("m3.bin",&size));
    firmware=3; calls=0;
    assert(!mhi_pcie_radio_file("m3.bin",&size) && calls==1);
    present="lfw-m3.bin";
    assert(mhi_pcie_radio_file("m3.bin",&size));
    calls=0;
    assert(!mhi_pcie_radio_file("board-2.bin",&size) && calls==0);
    /* what ath12k/0004-wcn7860-peach.patch asks for, by Android's name first and linux-firmware's second */
    static const char *const peach[][3] = {
        { "ath12k/WCN7860/hw2.0/aux_ucode.bin", "aux_ucode20.elf", "aux_ucode.bin" },
        { "ath12k/WCN7860/hw2.0/tmel_peach_20.elf", "tmel_peach_20.elf", "tmel.bin" },
        { "ath12k/WCN7860/hw2.0/qdss_trace_config_v2.cfg", "qdss_trace_config_v2.cfg", "qdss_trace_config.bin" },
        { "ath12k/WCN7860/hw2.0/phy_ucode20.elf", "phy_ucode20.elf", "m3.bin" },
    };
    ep_device=PEACH_DEVICE; firmware=0;
    for (unsigned i=0;i<4;i++) {
        present=peach[i][1]; calls=0; assert(mhi_pcie_radio_file(peach[i][0],&size) && calls==1);
        present=peach[i][2]; calls=0; assert(mhi_pcie_radio_file(peach[i][0],&size) && calls==2);
        present="other"; assert(!mhi_pcie_radio_file(peach[i][0],&size));
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "resolver.c"
            exe = Path(directory) / "resolver"
            src.write_text(harness + resolver + main)
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
