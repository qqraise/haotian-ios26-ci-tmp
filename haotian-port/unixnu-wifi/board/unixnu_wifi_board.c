/*
 * haotian (Xiaomi 15 Pro, O2) board inputs for the UniXNU Ath12kWifi module.
 *
 * All hardware facts below come from this phone's own device tree
 * (.tmp/local-inputs/fdt/live.dts: pcie@1c00000, qcom,cnss-peach@b0000000),
 * ANDROID-DRIVERS-20261217.md §§2/4/7 and the already device-verified
 * mhi_pcie_power.c / mhi_pcie_fw.c steps 2-7 (574 ms to AMSS, EE=2).
 *
 * PCIe0: parf 0x1c00000, phy 0x1c06000, dm_core 0x40000000 (DBI/ELBI/iATU),
 * gcc 0x100000, tlmm 0xf100000; PERST# GPIO 102, WLAN_EN GPIO 16,
 * SMMU streams 0x1400/0x1401, PDC s5f.v 876 mV. The endpoint is PEACH
 * 17cb:110e (WCN7860 / FastConnect 7900).
 *
 * Stage 2a: this file defines the lx_platform / nw_board callbacks and the
 * board power-up used by the module. It does not call nw_wifi_start yet: the
 * 128 component objects are linked in stage 2b, keeping each stage a single
 * verifiable change.
 */
#include <kern/clock.h>
#include <kern/kalloc.h>
#include <kern/locks.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <mach/mach_time.h>
#include <pexpert/pexpert.h>
#include <sys/param.h>
#include <sys/systm.h>
#include <vm/vm_kern.h>
#include "../mhi/mhi_pcie_private.h"
#include "nw_abi.h"

extern vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern vm_offset_t ml_io_map_wcomb(vm_offset_t phys_addr, vm_size_t size);
extern uint32_t mhi_pcie_ep_conf_read(unsigned where);
extern void mhi_pcie_ep_conf_write(unsigned where, uint32_t value);
extern uint64_t kvtophys(vm_offset_t va);
extern void _disable_preemption(void);
extern void _enable_preemption(void);
extern void nw_wifi_set_platform(const struct lx_platform *p);
extern int nw_wifi_start(const struct lx_platform *p, const struct nw_board *b);
extern int nw_wifi_step(void);

#define UNWIFI_SAY(...) mhi_pcie_say(__VA_ARGS__)

static uint64_t
u_now_ns(void)
{
	uint64_t ns = 0;

	absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
	return ns;
}

static uint64_t
u_now_ms(void)
{
	return u_now_ns() / 1000000ULL;
}

static uint64_t
u_boot_ns(void)
{
	uint64_t ns = 0;

	absolutetime_to_nanoseconds(mach_continuous_time(), &ns);
	return ns;
}

static void
u_sleep_ms(unsigned int ms)
{
	delay_for_interval((uint64_t)ms * 1000ULL, NSEC_PER_USEC);
}

static void
u_busy_delay_us(unsigned int us)
{
	delay_for_interval(us, NSEC_PER_USEC);
}

static void
u_poll(void)
{
	(void)nw_wifi_step();
}

static void
u_log(int level, const char *line)
{
	UNWIFI_SAY("unixnu-wifi (%d): %s", level, line ? line : "");
}

static void
u_halt(void)
{
	UNWIFI_SAY("unixnu-wifi: halted by the module");
	for (;;) {
		u_sleep_ms(1000);
	}
}

/* lx_platform.free takes no size: keep the allocation size just before the
 * returned pointer, the same trick UniXNU-sheng's hAlloc/hFree uses. */
static void *
u_alloc(size_t n)
{
	uint8_t *p = kalloc_data(n + 16, Z_WAITOK | Z_ZERO);

	if (p == NULL) {
		return NULL;
	}
	*(size_t *)p = n + 16;
	return p + 16;
}

static void
u_free(void *q)
{
	uint8_t *p;

	if (q == NULL) {
		return;
	}
	p = (uint8_t *)q - 16;
	kfree_data(p, *(size_t *)p);
}

/* Everything the endpoint reads or writes lives in lowdma (< 4 GB), where
 * mhi_pcie_radio_memory returns bus address == physical address. */
static void *
u_dma_alloc(size_t n, uint64_t *bus)
{
	uint64_t pa = 0;
	void *va = mhi_pcie_radio_memory(n, &pa);

	if (va != NULL && bus != NULL) {
		*bus = pa;
	}
	return va;
}

static void
u_dma_free(size_t n, void *p, uint64_t bus)
{
	(void)n;
	(void)bus;
	u_free(p);
}

static uint64_t
u_dma_map(void *p, size_t n, int dir)
{
	(void)n;
	(void)dir;
	return p == NULL ? 0 : kvtophys((vm_offset_t)p);
}

static void
u_dma_sync(uint64_t bus, size_t n, int dir)
{
	(void)bus;
	(void)n;
	(void)dir;
}

static int
u_fw_get(const char *name, const uint8_t **data, size_t *size)
{
	uint64_t bytes = 0;
	const uint8_t *p = name ? mhi_pcie_radio_file(name, &bytes) : NULL;

	if (p == NULL || bytes == 0 || bytes > 64 * 1024 * 1024) {
		return -1;
	}
	*data = p;
	*size = (size_t)bytes;
	return 0;
}

static void
u_preempt_disable(void)
{
	_disable_preemption();
}

static void
u_preempt_enable(void)
{
	_enable_preemption();
}

static const struct lx_platform u_platform = {
	u_now_ms, u_sleep_ms, u_poll, u_log, u_halt, u_alloc, u_free,
	u_dma_alloc, u_dma_free, u_dma_map, u_dma_sync, u_fw_get,
	u_now_ns, u_boot_ns, u_busy_delay_us, u_preempt_disable, u_preempt_enable,
};

static vm_offset_t u_bar;
static uint64_t u_bar_pa, u_bar_size, u_msi_pa;
static uint32_t u_msi_cap;

/* Bit 31 of off asks for a capability at u_msi_cap, as UniXNU's nw_board does. */
static unsigned
u_cfg_offset(int off)
{
	uint32_t o = (uint32_t)off;

	if (o & 0x80000000u) {
		return u_msi_cap + (o & 0x7fffffffu);
	}
	return o;
}

static int
u_cfg_read(int off, int size, uint32_t *v)
{
	uint32_t w;

	if (v == NULL || (size != 1 && size != 2 && size != 4)) {
		return -1;
	}
	w = mhi_pcie_ep_conf_read(u_cfg_offset(off));
	if (size == 4) {
		*v = w;
	} else {
		unsigned shift = ((size == 2) ? (u_cfg_offset(off) & 2) : (u_cfg_offset(off) & 3)) * 8;
		*v = (w >> shift) & ((size == 2) ? 0xffffu : 0xffu);
	}
	return 0;
}

static int
u_cfg_write(int off, int size, uint32_t v)
{
	unsigned where = u_cfg_offset(off);

	if (size != 1 && size != 2 && size != 4) {
		return -1;
	}
	if (size == 4) {
		mhi_pcie_ep_conf_write(where, v);
		return 0;
	}
	{
		unsigned shift = ((size == 2) ? (where & 2) : (where & 3)) * 8;
		uint32_t mask = ((size == 2) ? 0xffffu : 0xffu) << shift;
		uint32_t w = mhi_pcie_ep_conf_read(where & ~3u);

		mhi_pcie_ep_conf_write(where & ~3u, (w & ~mask) | ((v << shift) & mask));
	}
	return 0;
}

static int
u_msi_target(uint32_t *lo, uint32_t *hi, uint32_t *data)
{
	if (lo == NULL || hi == NULL || data == NULL || u_msi_pa == 0) {
		return -1;
	}
	*lo = (uint32_t)u_msi_pa;
	*hi = (uint32_t)(u_msi_pa >> 32);
	*data = 0;
	return 0;
}

static struct nw_board u_board = {
	.bar = NULL,
	.bar_len = 0,
	.device_id = 0x110e,              /* PEACH, haotian's own endpoint */
	.msi_cap = 0,
	.irq_base = 1000,                 /* same vector base as UniXNU-sheng */
	.cfg_read = u_cfg_read,
	.cfg_write = u_cfg_write,
	.msi_target = u_msi_target,
	.map_phys = NULL,
	.diagnostics = 0,
	.pci_mrrs = 512,
};

const struct lx_platform *
unixnu_wifi_platform(void)
{
	return &u_platform;
}

const struct nw_board *
unixnu_wifi_board(void)
{
	return &u_board;
}

/*
 * Bring PCIe0 and the card to mission mode using the already device-verified
 * steps 2-7, then fill nw_board from the endpoint's BAR0 and PCI capability.
 * Returns 0 when the board inputs are ready for nw_wifi_start.
 */
int
unixnu_wifi_board_start(void)
{
	static const struct mhi_pcie_windows windows = {
		.parf = 0x01c00000,
		.phy = 0x01c06000,
		.dm_core = 0x40000000,
		.gcc = 0x100000,
		.tlmm = 0x0f100000,
	};
	static const struct mhi_pcie_card card = {
		.parf = 0x01c00000,
		.dm_core = 0x40000000,
		.conf = 0x40100000,
		.bar0 = 0x40400000,
	};
	uint32_t cap, hdr;

	if (!mhi_pcie_power_up(&windows) || !mhi_pcie_firmware(&card)) {
		UNWIFI_SAY("unixnu-wifi: PCIe0 / AMSS bring-up failed");
		return -1;
	}
	if (!mhi_pcie_radio_registers(&u_bar_pa, &u_bar_size) || u_bar_size == 0) {
		UNWIFI_SAY("unixnu-wifi: BAR0 unavailable");
		return -1;
	}
	u_bar = ml_io_map_wcomb(u_bar_pa, u_bar_size);
	if (u_bar == 0) {
		UNWIFI_SAY("unixnu-wifi: BAR0 cannot be mapped");
		return -1;
	}
	u_board.device_id = (uint16_t)mhi_pcie_radio_device();
	u_board.bar = (void *)u_bar;
	u_board.bar_len = (size_t)u_bar_size;
	/* Walk the endpoint's PCI capability list from the standard header (0x34) for MSI (0x05). */
	hdr = mhi_pcie_ep_conf_read(0x34) & 0xff;
	for (unsigned i = 0; i < 48 && hdr >= 0x40 && (hdr & 3) == 0; i++) {
		cap = mhi_pcie_ep_conf_read(hdr);
		if ((cap & 0xff) == 0x05) {
			u_msi_cap = hdr;
			break;
		}
		hdr = (cap >> 8) & 0xff;
	}
	u_board.msi_cap = (uint16_t)u_msi_cap;
	{
		void *msi = mhi_pcie_radio_memory(4096, &u_msi_pa);

		if (msi == NULL) {
			UNWIFI_SAY("unixnu-wifi: no low DMA memory for MSI target");
			return -1;
		}
	}
	UNWIFI_SAY("unixnu-wifi: board ready device=%#x bar=%#llx+%#llx msi=%#x msi_pa=%#llx",
	    u_board.device_id, u_bar_pa, u_bar_size, u_msi_cap, u_msi_pa);
	nw_wifi_set_platform(&u_platform);
	return nw_wifi_start(&u_platform, &u_board);
}
