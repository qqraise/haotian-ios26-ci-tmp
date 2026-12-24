/*
 * Stage 3b: connect the UniXNU Ath12kWifi station to the kernel's existing
 * iOS 26 Apple80211 bridge (annibale_apple80211.c + annibale_sta.c), which is
 * already compiled into this kernel. The HakiOS annibale_lx.c caller of
 * annibale_sta_attach() was removed with mk-ath12k.sh in stage 3a, so this file
 * supplies the ops from the UniXNU module instead.
 *
 * Control plane only: switch, scan, join, leave, status and link events.
 * Ethernet rx/tx onto en0 is stage 3c.
 */
#include <kern/clock.h>
#include <libkern/libkern.h>
#include <mach/mach_types.h>
#include <sys/errno.h>
#include <sys/param.h>
#include <sys/systm.h>
#include <sys/annibale_sta.h>
#include <sys/annibale_net.h>
#include <sys/kpi_mbuf.h>
#include "nw_abi.h"

extern void nw_wifi_set_events(const struct nw_wifi_events *ev);
extern int nw_wifi_scan_frequencies(const uint8_t *ssid, size_t len, const uint32_t *mhz, size_t count);
extern int nw_wifi_connect(const uint8_t *ssid, size_t len, const uint8_t *bssid,
                           const char *pass, size_t plen);
extern void nw_wifi_disconnect(void);
extern void nw_wifi_power(int enabled);
extern int nw_wifi_bss_count(void);
extern int nw_wifi_bss_get(int i, struct nw_bss_info *out);
extern void nw_wifi_status_get(struct nw_wifi_status *st);
extern int nw_wifi_step(void);
extern int nw_wifi_tx_packet_ex(void *context, size_t length, nw_packet_reader reader,
                                void (*release)(void *), uint32_t csum_flags, int *wake_needed);
extern void annibale_sta_attach(const struct annibale_sta_ops *ops);
extern void annibale_sta_lost(int error);

static void
u_sleep_ms(unsigned int ms)
{
	delay_for_interval((uint64_t)ms * 1000ULL, NSEC_PER_USEC);
}

static volatile int u_scan_done, u_connect_done, u_connect_result;

static void
u_on_scan_done(void)
{
	u_scan_done = 1;
}

static void
u_on_connect_done(int result)
{
	u_connect_result = result;
	u_connect_done = 1;
}

static void
u_on_link_lost(int reason)
{
	annibale_sta_lost(reason);
}

static void
u_on_rx(const uint8_t *eth, size_t len)
{
	if (eth != NULL && len <= ANNIBALE_NET_FRAME_MAX) {
		annibale_net_input(eth, len);
	}
}

static void
u_on_rx_flush(void)
{
}

static void
u_on_rx_packet(void *context, size_t length, nw_packet_reader reader)
{
	uint8_t frame[ANNIBALE_NET_FRAME_MAX];

	if (length <= sizeof(frame) && reader(context, 0, frame, length) == 0) {
		annibale_net_input(frame, length);
	}
}

static void
u_on_link_update(const struct nw_wifi_status *status)
{
	annibale_net_link_state(status != NULL && status->state >= NW_STA_UP);
}

static void
u_on_rx_packet_ex(void *context, size_t length, nw_packet_reader reader, __unused uint32_t csum_flags)
{
	u_on_rx_packet(context, length, reader);
}

/* Copy the mbuf chain into a single low-level buffer whose lifetime the module
 * owns until it calls release on its wireless worker. */
static int
u_buf_reader(void *context, size_t offset, void *destination, size_t length)
{
	const uint8_t *base = context;

	memcpy(destination, base + offset, length);
	return 0;
}

static void
u_buf_release(void *context)
{
	kfree_data(context, *(size_t *)((uint8_t *)context - 16));
}

static bool
u_link_transmit(mbuf_t packet, size_t length)
{
	size_t total = (length + 15) & ~15u;
	uint8_t *buf, *frame;
	int wake = 0;

	if (length == 0 || length > ANNIBALE_NET_FRAME_MAX) {
		return false;
	}
	buf = kalloc_data(total + 16, Z_WAITOK | Z_ZERO);
	if (buf == NULL) {
		return false;
	}
	*(size_t *)buf = total + 16;
	frame = buf + 16;
	if (mbuf_copydata(packet, 0, length, frame) != 0) {
		kfree_data(buf, total + 16);
		return false;
	}
	if (nw_wifi_tx_packet_ex(frame, length, u_buf_reader, u_buf_release, 0, &wake) != 0) {
		kfree_data(buf, total + 16);
		return false;
	}
	return true;
}

static struct annibale_net_link u_net_link = {
	.name = "UniXNU Ath12kWifi (PEACH)",
	.wireless = true,
	.up = false,
	.transmit = u_link_transmit,
	.poll = NULL,
};

static const struct nw_wifi_events u_events = {
	u_on_scan_done, u_on_connect_done, u_on_link_lost,
	u_on_rx, u_on_rx_flush, u_on_rx_packet, u_on_link_update, u_on_rx_packet_ex,
};

static int
u_ops_power(bool on)
{
	nw_wifi_power(on ? 1 : 0);
	for (unsigned i = 0; i < 20; i++) {
		(void)nw_wifi_step();
		u_sleep_ms(10);
	}
	return 0;
}

static int
u_ops_scan(const struct annibale_sta_scan *what)
{
	uint32_t mhz[64];
	size_t count = 0;

	if (what->frequency_count > 64) {
		return EINVAL;
	}
	for (unsigned i = 0; i < what->frequency_count; i++) {
		mhz[count++] = what->frequencies[i];
	}
	u_scan_done = 0;
	if (nw_wifi_scan_frequencies(what->ssid_length ? what->ssid : NULL,
	    what->ssid_length, count ? mhz : NULL, count) != 0) {
		return EIO;
	}
	for (unsigned i = 0; i < 1500 && !u_scan_done; i++) {
		(void)nw_wifi_step();
		u_sleep_ms(10);
	}
	return u_scan_done ? 0 : ETIMEDOUT;
}

static void
u_ops_heard(void (*each)(const struct annibale_sta_bss *bss, void *context), void *context)
{
	int n = nw_wifi_bss_count();

	for (int i = 0; i < n; i++) {
		struct nw_bss_info info;
		struct annibale_sta_bss bss;

		if (nw_wifi_bss_get(i, &info) != 0) {
			continue;
		}
		bzero(&bss, sizeof(bss));
		memcpy(bss.bssid, info.bssid, sizeof(bss.bssid));
		bss.ssid_length = info.ssid_len > sizeof(bss.ssid) ? sizeof(bss.ssid) : info.ssid_len;
		memcpy(bss.ssid, info.ssid, bss.ssid_length);
		bss.frequency = (uint16_t)info.freq_mhz;
		bss.rssi = info.signal_dbm;
		bss.beacon_interval = info.beacon_int;
		bss.capability = info.caps;
		bss.age_ms = info.age_ms;
		bss.elements_length = info.ie_len > sizeof(bss.elements) ? sizeof(bss.elements) : info.ie_len;
		memcpy(bss.elements, info.ie, bss.elements_length);
		each(&bss, context);
	}
}

static int
u_ops_join(const struct annibale_sta_join *what)
{
	const char *pass = NULL;
	size_t plen = 0;

	if (what->security == ANNIBALE_STA_WPA2_PSK) {
		if (what->passphrase_length) {
			pass = (const char *)what->passphrase;
			plen = what->passphrase_length;
		} else {
			pass = (const char *)what->pmk;
			plen = sizeof(what->pmk);
		}
	}
	u_connect_done = 0;
	u_connect_result = -1;
	if (nw_wifi_connect(what->ssid, what->ssid_length, what->bssid, pass, plen) != 0) {
		return EIO;
	}
	for (unsigned i = 0; i < 3000 && !u_connect_done; i++) {
		(void)nw_wifi_step();
		u_sleep_ms(10);
	}
	if (!u_connect_done) {
		return ETIMEDOUT;
	}
	return u_connect_result == 0 ? 0 : EIO;
}

static int
u_ops_leave(void)
{
	nw_wifi_disconnect();
	return 0;
}

static void
u_ops_state(struct annibale_sta_state *state)
{
	struct nw_wifi_status st;

	bzero(state, sizeof(*state));
	nw_wifi_status_get(&st);
	switch (st.state) {
	case NW_STA_OFF:
		state->phase = ANNIBALE_STA_OFF;
		break;
	case NW_STA_SCANNING:
		state->phase = ANNIBALE_STA_SCANNING;
		break;
	case NW_STA_AUTH:
	case NW_STA_ASSOC:
	case NW_STA_KEYS:
		state->phase = ANNIBALE_STA_JOINING;
		break;
	case NW_STA_UP:
		state->phase = ANNIBALE_STA_JOINED;
		break;
	default:
		state->phase = ANNIBALE_STA_IDLE;
		break;
	}
	if (st.state >= NW_STA_AUTH) {
		memcpy(state->bss.bssid, st.bssid, sizeof(state->bss.bssid));
		state->bss.ssid_length = st.ssid_len > sizeof(state->bss.ssid) ? sizeof(state->bss.ssid) : st.ssid_len;
		memcpy(state->bss.ssid, st.ssid, state->bss.ssid_length);
		state->bss.frequency = (uint16_t)st.freq_mhz;
		state->bss.rssi = st.signal_dbm;
	}
	state->tx_mbps = st.tx_rate_100kbps / 10000u;
	state->last_error = st.result;
}

static unsigned
u_ops_channels(struct annibale_sta_channel *channels, unsigned most)
{
	static const uint16_t freqs[] = {
		2412, 2417, 2422, 2427, 2432, 2437, 2442, 2447, 2452, 2457, 2462, 2467, 2472,
		5180, 5200, 5220, 5240, 5260, 5280, 5300, 5320, 5500, 5520, 5540, 5560,
		5580, 5600, 5620, 5640, 5660, 5680, 5700, 5745, 5765, 5785, 5805, 5825,
	};
	unsigned n = sizeof(freqs) / sizeof(freqs[0]);

	if (most < n) {
		n = most;
	}
	for (unsigned i = 0; i < n; i++) {
		channels[i].frequency = freqs[i];
		channels[i].flags = (freqs[i] >= 5180 && freqs[i] <= 5320) ? ANNIBALE_STA_CHANNEL_PASSIVE : 0;
	}
	return n;
}

static int
u_ops_powersave(__unused bool on)
{
	return 0;
}

static struct annibale_sta_ops u_sta_ops = {
	.power = u_ops_power,
	.scan = u_ops_scan,
	.heard = u_ops_heard,
	.join = u_ops_join,
	.leave = u_ops_leave,
	.state = u_ops_state,
	.channels = u_ops_channels,
	.powersave = u_ops_powersave,
	.address = { 0x02, 0x00, 0x00, 0x00, 0x00, 0x01 },
};

void
unixnu_wifi_sta_attach(void)
{
	struct nw_wifi_status st;

	bzero(&st, sizeof(st));
	nw_wifi_status_get(&st);
	if (st.mac[0] != 0 || st.mac[1] != 0 || st.mac[2] != 0 || st.mac[3] != 0 ||
	    st.mac[4] != 0 || st.mac[5] != 0) {
		memcpy(u_net_link.address, st.mac, sizeof(u_net_link.address));
		memcpy(u_sta_ops.address, st.mac, sizeof(u_sta_ops.address));
	}
	nw_wifi_set_events(&u_events);
	if (!annibale_net_attach(&u_net_link)) {
		printf("unixnu-wifi: en0 already has a link; frames go nowhere\n");
	}
	annibale_sta_attach(&u_sta_ops);
}
