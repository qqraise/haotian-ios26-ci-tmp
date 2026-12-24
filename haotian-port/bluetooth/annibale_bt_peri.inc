/*
 * WCN7861 / Peach v2 (Brahma) Bluetooth bring-up over the K90/HackiOS BT
 * driver: PERI cold-boot protocol, 8 Mbps, PERI/TME-L firmware, ACTIVATE BT,
 * then standard H4/EDL firmware and LE scan. Ported from the hardware-verified
 * sequence in soundmidsummer-cloud/haotian-hakios patches 0032..0036, kept
 * behind bt_peach() so the K90 WCN7850 H4 path is unchanged.
 *
 * Included before bring_up() in annibale_bt_hci.c.
 */
#define BT_PERI_QCA_SEGMENT      243u
#define BT_PERI_CA_SEGMENT       BT_PERI_QCA_SEGMENT
#define BT_PERI_TLV_REQUEST      0x1e
#define BT_PERI_CMD_MOST         (4u + 2u + BT_PERI_QCA_SEGMENT)
#define BT_PERI_H4_ISO           0x05
#define BT_PERI_H4_SCO           0x03

static uint16_t
bt_peri_le16(const uint8_t *p)
{
	return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t
bt_peri_le32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static uint64_t
bt_peri_now_us(void)
{
	uint64_t ns = 0;

	absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
	return ns / 1000ULL;
}

static bool
bt_peri_get_byte(uint8_t *byte, uint64_t deadline_us)
{
	for (;;) {
		uint32_t have = 0;
		const uint8_t *rx = annibale_bt_uart_rx(&have);

		if (have != 0) {
			*byte = rx[0];
			annibale_bt_uart_take(1);
			return true;
		}
		if (bt_peri_now_us() >= deadline_us) {
			return false;
		}
		(void)annibale_bt_uart_poll();
		delay_for_interval(100, NSEC_PER_USEC);
	}
}

static unsigned
bt_peri_check_notif(const uint8_t *ev, unsigned len)
{
	if (len >= 8 && ev[0] == 0x34u && ev[1] == 0 && ev[2] == 0xffu && ev[4] == 0xf0u) {
		if (ev[5] == 3u && ev[6] == 0u && ev[7] == 0u) {
			return 1u;
		}
		if (ev[5] == 3u && ev[6] == 0u && ev[7] == 3u) {
			return 2u;
		}
		if (ev[5] == 2u && ev[6] == 1u && ev[7] == 1u) {
			return 3u;
		}
	}
	return 0u;
}

static int
bt_peri_rx_frame(uint8_t *buf, unsigned cap, uint64_t deadline_us, bool stop_on_wake_ack)
{
	for (unsigned skips = 0; skips < 64; skips++) {
		uint8_t b = 0;

		if (!bt_peri_get_byte(&b, deadline_us)) {
			return 0;
		}
		if (b == 0xfdu) {
			static const uint8_t ack[] = { 0xfcu };

			bt_peri_ibs_sleeping = false;
			(void)annibale_bt_uart_write(ack, sizeof(ack));
			continue;
		}
		if (b == 0xfcu) {
			bt_peri_ibs_sleeping = false;
			if (stop_on_wake_ack) {
				buf[0] = 0xfcu;
				return 1;
			}
			continue;
		}
		if (b == 0xfeu) {
			bt_peri_ibs_sleeping = true;
			continue;
		}
		unsigned hdr = 0;

		if (b == 0x34u) {
			hdr = 4u;
		} else if (b == H4_EVENT) {
			hdr = 3u;
		} else if (b == BT_PERI_H4_SCO) {
			hdr = 4u;
		} else if (b == H4_ACL || b == BT_PERI_H4_ISO) {
			hdr = 5u;
		} else {
			continue;
		}
		if (cap < hdr) {
			return -1;
		}
		buf[0] = b;
		uint64_t fdl = bt_peri_now_us() + 500000ULL;

		if (fdl > deadline_us) {
			fdl = deadline_us;
		}
		for (unsigned i = 1; i < hdr; i++) {
			if (!bt_peri_get_byte(&buf[i], fdl)) {
				return -1;
			}
		}
		unsigned plen = 0;

		if (b == 0x34u) {
			plen = buf[3];
		} else if (b == H4_EVENT) {
			plen = buf[2];
		} else if (b == BT_PERI_H4_SCO) {
			plen = buf[3];
		} else if (b == H4_ACL) {
			plen = bt_peri_le16(buf + 3);
		} else {
			plen = (unsigned)buf[3] | (((unsigned)buf[4] & 0x3fu) << 8);
		}
		unsigned total = hdr + plen;

		for (unsigned i = hdr; i < total; i++) {
			uint8_t tmp = 0;

			if (!bt_peri_get_byte(&tmp, fdl)) {
				return -1;
			}
			if (i < cap) {
				buf[i] = tmp;
			}
		}
		if (total > cap) {
			continue;
		}
		unsigned notif = bt_peri_check_notif(buf, total);

		if (notif != 0) {
			bt_peri_notified |= 1u << notif;
			continue;
		}
		return (int)total;
	}
	return 0;
}

static bool
bt_peri_wake(void)
{
	static const uint8_t wake[] = { 0xfdu };
	uint8_t buf[520];

	for (unsigned attempt = 0; attempt < 10; attempt++) {
		if (!annibale_bt_uart_write(wake, sizeof(wake))) {
			return false;
		}
		uint64_t deadline = bt_peri_now_us() + 50000ULL;

		for (unsigned n = 0; n < 16; n++) {
			int rc = bt_peri_rx_frame(buf, sizeof(buf), deadline, true);

			if (rc == 1 && buf[0] == 0xfcu) {
				bt_peri_ibs_sleeping = false;
				return true;
			}
			if (rc <= 0) {
				break;
			}
		}
	}
	bt_say("bt: IBS wake (0xFD -> 0xFC) timed out\n");
	return false;
}

static bool
bt_peri_send(const uint8_t *bytes, unsigned length)
{
	if (bt_peri_ibs_enabled && bt_peri_ibs_sleeping && !bt_peri_wake()) {
		return false;
	}
	return annibale_bt_uart_write(bytes, length);
}

static void
bt_peri_log_hex(const char *tag, const uint8_t *buf, unsigned total)
{
	for (unsigned i = 0; i < total; i += 16) {
		char line[16 * 3 + 1];
		unsigned at = 0;

		for (unsigned j = i; j < total && j < i + 16; j++) {
			at += (unsigned)snprintf(line + at, sizeof(line) - at, "%02x ", buf[j]);
		}
		bt_say("bt: %s +%u: %s\n", tag, i, line);
	}
}

static bool
bt_peri_expect(const char *tag, uint16_t op, uint8_t sub, uint8_t ss, bool allow_status,
    uint8_t *ev, unsigned cap, unsigned timeout_ms, uint8_t *status_out, unsigned *len_out)
{
	uint64_t deadline = bt_peri_now_us() + (uint64_t)timeout_ms * 1000ULL;

	for (unsigned n = 0; n < 32; n++) {
		int len = bt_peri_rx_frame(ev, cap, deadline, false);

		if (len <= 0) {
			break;
		}
		if (ev[0] != 0x34u || len < 9 || ev[1] != 0 || ev[2] != 0xffu || ev[4] != 0xf0u) {
			continue;
		}
		if (allow_status && len >= 10 && ev[5] == 0u && bt_peri_le16(ev + 8) == op) {
			if (status_out) {
				*status_out = ev[6];
			}
			if (len_out) {
				*len_out = (unsigned)len;
			}
			return true;
		}
		if (len >= 11 && ev[5] == 1u && bt_peri_le16(ev + 7) == op && ev[10] == sub) {
			if (op == 0xfff0u && (len < 12 || ev[11] != ss)) {
				continue;
			}
			if (status_out) {
				*status_out = ev[9];
			}
			if (len_out) {
				*len_out = (unsigned)len;
			}
			return true;
		}
	}
	bt_say("bt: PERI %s timed out\n", tag);
	return false;
}

static bool
bt_peri_wait_notif(const char *tag, unsigned which, unsigned timeout_ms)
{
	uint8_t ev[520];
	uint64_t deadline = bt_peri_now_us() + (uint64_t)timeout_ms * 1000ULL;

	while (!(bt_peri_notified & (1u << which))) {
		int len = bt_peri_rx_frame(ev, sizeof(ev), deadline, false);

		if (bt_peri_notified & (1u << which)) {
			break;
		}
		if (len <= 0 && bt_peri_now_us() >= deadline) {
			bt_say("bt: PERI notif %s (#%u) timed out\n", tag, which);
			return false;
		}
	}
	bt_peri_notified &= ~(1u << which);
	return true;
}

static bool
bt_peri_nvm_tags(const uint8_t *data, uint32_t size, uint32_t *addr_off, uint32_t *baud_off, uint32_t *ibs_off)
{
	uint32_t off = 4u;

	*addr_off = 0xffffffffu;
	*baud_off = 0xffffffffu;
	*ibs_off = 0xffffffffu;
	if (size < 4u || data[0] != 2u || (bt_peri_le32(data) >> 8) != size - 4u) {
		return false;
	}
	while (off < size) {
		if (size - off < 12u) {
			return false;
		}
		uint16_t tag = bt_peri_le16(data + off);
		uint16_t n = bt_peri_le16(data + off + 2u);

		if ((uint32_t)n > size - off - 12u) {
			return false;
		}
		if (tag == 2u && n == 6u) {
			*addr_off = off + 12u;
		} else if (tag == 17u && n >= 2u) {
			*baud_off = off + 13u;
		} else if (tag == 27u && n >= 2u) {
			*ibs_off = off + 13u;
		}
		off += 12u + (uint32_t)n;
	}
	return true;
}

static bool
bt_peri_download(const char *name, bool is_nvm, bool is_tmel)
{
	uint64_t size64 = 0;
	const uint8_t *data = annibale_image_file("fw", name, &size64, NULL);
	uint32_t addr_off = 0xffffffffu, baud_off = 0xffffffffu, ibs_off = 0xffffffffu;
	uint8_t pkt[256], ev[520];

	if (data == NULL || size64 < 24u || size64 > 262144u) {
		bt_say("bt: PERI fw /fw/%s missing or bad size (%llu)\n", name, (unsigned long long)size64);
		return false;
	}
	uint32_t size = (uint32_t)size64;

	if (is_nvm && !bt_peri_nvm_tags(data, size, &addr_off, &baud_off, &ibs_off)) {
		bt_say("bt: PERI NVM /fw/%s invalid TLV\n", name);
		return false;
	}
	uint8_t ss = is_tmel ? 3u : 0u;
	uint32_t segs = (size + BT_PERI_QCA_SEGMENT - 1u) / BT_PERI_QCA_SEGMENT;
	uint64_t t0 = bt_peri_now_us();

	for (uint32_t off = 0; off < size;) {
		uint32_t n = size - off;

		if (n > BT_PERI_QCA_SEGMENT) {
			n = BT_PERI_QCA_SEGMENT;
		}
		pkt[0] = 0x31u;
		pkt[1] = 0x00u;
		pkt[2] = 0xf0u;
		pkt[3] = 0xffu;
		pkt[4] = (uint8_t)(n + 3u);
		pkt[5] = 0x06u;
		pkt[6] = ss;
		pkt[7] = (uint8_t)n;
		memcpy(pkt + 8, data + off, n);
		if (is_nvm) {
			if (baud_off != 0xffffffffu && baud_off >= off && baud_off - off < n) {
				pkt[8 + (baud_off - off)] = 0x15u;
			}
			if (ibs_off != 0xffffffffu && ibs_off >= off && ibs_off - off < n) {
				pkt[8 + (ibs_off - off)] |= 1u;
			}
		}
		if (!bt_peri_send(pkt, 8u + n)) {
			bt_say("bt: PERI %s TX failed at %u/%u\n", name, off, size);
			return false;
		}
		bool wait = is_nvm || (off + n >= size);

		if (wait) {
			uint8_t st = 0xffu;

			if (!bt_peri_expect(name, 0xfff0u, 6u, ss, false, ev, sizeof(ev), 3000, &st, NULL) || st != 0) {
				bt_say("bt: PERI %s refused at %u/%u (st=%#x)\n", name, off, size, st);
				return false;
			}
		}
		off += n;
	}
	bt_say("bt: PERI loaded /fw/%s (%u B, %u segs) in %llu ms\n", name, size, segs,
	    (unsigned long long)((bt_peri_now_us() - t0) / 1000ULL));
	return true;
}

static bool
bt_peri_hci_expect_cc(const char *tag, uint16_t opcode, int sub, uint8_t *ev, unsigned cap,
    unsigned timeout_ms, unsigned *len_out)
{
	uint64_t deadline = bt_peri_now_us() + (uint64_t)timeout_ms * 1000ULL;

	for (unsigned n = 0; n < 64; n++) {
		int len = bt_peri_rx_frame(ev, cap, deadline, false);

		if (len <= 0) {
			break;
		}
		if (ev[0] == H4_ACL || ev[0] == 0x34u) {
			continue;
		}
		if (ev[0] == H4_EVENT && ev[1] == 0xffu) {
			if (opcode == 0xfc00u && sub >= 0 && len >= 6 && ev[3] == 0 && ev[4] == (uint8_t)sub) {
				if (len_out) {
					*len_out = (unsigned)len;
				}
				return true;
			}
			continue;
		}
		if (ev[0] == H4_EVENT && ev[1] == EV_COMMAND_COMPLETE && len >= 7 &&
		    bt_peri_le16(ev + 4) == opcode) {
			if (sub >= 0 && ev[6] == 0u && (len < 8 || ev[7] != (uint8_t)sub)) {
				continue;
			}
			if (len_out) {
				*len_out = (unsigned)len;
			}
			return true;
		}
	}
	bt_say("bt: HCI %s (op %#x) timed out\n", tag, opcode);
	return false;
}

static bool
bt_peri_edl_getver(const char *tag, uint16_t *patch_out)
{
	static const uint8_t cmd[] = { 1, 0x00, 0xfc, 1, 0x19 };
	uint8_t ev[520];
	unsigned len = 0;

	if (!bt_peri_send(cmd, sizeof(cmd)) ||
	    !bt_peri_hci_expect_cc(tag, 0xfc00u, 0x19, ev, sizeof(ev), 2000, &len)) {
		return false;
	}
	unsigned off = 0;

	if (ev[1] == EV_COMMAND_COMPLETE && ev[6] == 0) {
		off = (len >= 21u && ev[7] == 0x19u) ? 9u : 7u;
	} else if (ev[1] == 0xffu && len >= 17u) {
		off = 5u;
	}
	if (off == 0 || len < off + 12u) {
		bt_peri_log_hex(tag, ev, len);
		return false;
	}
	chip.product = bt_peri_le32(ev + off);
	chip.patch = bt_peri_le16(ev + off + 4u);
	chip.rom = bt_peri_le16(ev + off + 6u);
	chip.soc = bt_peri_le32(ev + off + 8u);
	uint32_t soc_ver = chip.soc << 16 | chip.rom;

	chip.rom_ver = (uint8_t)(((soc_ver & 0xf00u) >> 4) | (soc_ver & 0xfu));
	bt_say("bt: %s: product=%#x patch=%#x rom=%#x soc_id=%#x (ROM file %02x)\n", tag,
	    chip.product, chip.patch, chip.rom, chip.soc, chip.rom_ver);
	if (patch_out) {
		*patch_out = chip.patch;
	}
	return true;
}

static uint16_t
bt_peri_edl_get_bid(void)
{
	static const uint8_t cmd[] = { 1, 0x00, 0xfc, 1, 0x20 };
	uint8_t ev[520];
	unsigned len = 0;

	if (!bt_peri_send(cmd, sizeof(cmd)) ||
	    !bt_peri_hci_expect_cc("edl_bid", 0xfc00u, 0x20, ev, sizeof(ev), 1000, &len)) {
		return 0u;
	}
	bt_peri_log_hex("edl_bid", ev, len);
	if (ev[1] == EV_COMMAND_COMPLETE && ev[6] == 0 && len >= 11u) {
		return (uint16_t)(((uint16_t)ev[9] << 8) | ev[10]);
	}
	if (ev[1] == 0xffu && len >= 8u && ev[5] == 0) {
		return (uint16_t)(((uint16_t)ev[6] << 8) | ev[7]);
	}
	return 0u;
}

static bool
bt_peri_hci_download(const char *name, bool is_nvm, const uint8_t bd_addr[6])
{
	uint64_t size64 = 0;
	const uint8_t *data = annibale_image_file("fw", name, &size64, NULL);
	uint32_t addr_off = 0xffffffffu, baud_off = 0xffffffffu, ibs_off = 0xffffffffu;
	uint8_t pkt[BT_PERI_CMD_MOST], ev[520];

	if (data == NULL || size64 < 28u || size64 > 524288u) {
		bt_say("bt: HCI fw /fw/%s missing or bad size (%llu)\n", name, (unsigned long long)size64);
		return false;
	}
	uint32_t size = (uint32_t)size64;

	if (is_nvm && !bt_peri_nvm_tags(data, size, &addr_off, &baud_off, &ibs_off)) {
		bt_say("bt: HCI NVM /fw/%s invalid TLV\n", name);
		return false;
	}
	uint32_t segs = (size + BT_PERI_QCA_SEGMENT - 1u) / BT_PERI_QCA_SEGMENT;
	uint64_t t0 = bt_peri_now_us();

	for (uint32_t off = 0; off < size;) {
		uint32_t n = size - off;

		if (n > BT_PERI_QCA_SEGMENT) {
			n = BT_PERI_QCA_SEGMENT;
		}
		pkt[0] = H4_COMMAND;
		pkt[1] = 0x00u;
		pkt[2] = 0xfcu;
		pkt[3] = (uint8_t)(n + 2u);
		pkt[4] = BT_PERI_TLV_REQUEST;
		pkt[5] = (uint8_t)n;
		memcpy(pkt + 6, data + off, n);
		if (is_nvm) {
			if (baud_off != 0xffffffffu && baud_off >= off && baud_off - off < n) {
				pkt[6 + (baud_off - off)] = 0x15u;
			}
			if (ibs_off != 0xffffffffu && ibs_off >= off && ibs_off - off < n) {
				pkt[6 + (ibs_off - off)] |= 1u;
			}
			if (bd_addr != NULL && addr_off != 0xffffffffu) {
				for (uint32_t k = 0; k < 6u; k++) {
					uint32_t pos = addr_off + k;

					if (pos >= off && pos - off < n) {
						pkt[6 + (pos - off)] = bd_addr[k];
					}
				}
			}
		}
		if (!bt_peri_send(pkt, 6u + n)) {
			bt_say("bt: HCI %s TX failed at %u/%u\n", name, off, size);
			return false;
		}
		bool wait = is_nvm || (off + n >= size);

		if (wait) {
			unsigned len = 0;

			if (!bt_peri_hci_expect_cc(name, 0xfc00u, BT_PERI_TLV_REQUEST, ev, sizeof(ev), 3000, &len)) {
				return false;
			}
			uint8_t st = (ev[1] == EV_COMMAND_COMPLETE) ? ev[6] : ev[5];

			if (st != 0) {
				bt_say("bt: HCI %s refused at %u/%u (st=%#x)\n", name, off, size, st);
				return false;
			}
		}
		off += n;
	}
	bt_say("bt: HCI loaded /fw/%s (%u B, %u segs) in %llu ms\n", name, size, segs,
	    (unsigned long long)((bt_peri_now_us() - t0) / 1000ULL));
	return true;
}

static bool
bt_peri_selected(void)
{
	uint32_t explicit_peri = 0;

	if (PE_parse_boot_argn("bt_peri", &explicit_peri, sizeof(explicit_peri)) && explicit_peri != 0) {
		return true;
	}
	if (!bt_peach()) {
		return false;
	}
	uint64_t size = 0;

	return annibale_image_file("fw", "brhperifw20.tlv", &size, NULL) != NULL;
}

static bool
bt_peri_bringup(bool full, uint8_t addr_out[6], char *nvm_used, size_t nvm_size,
    uint16_t *rom_patch_out, uint32_t *manufacturer_out)
{
	static const uint8_t ver_cmd[] = { 0x31, 0x00, 0xf0, 0xff, 0x02, 0x05, 0x00 };
	static const uint8_t baud_cmd[] = { 0x31, 0x00, 0xf1, 0xff, 0x02, 0x02, 0x15 };
	static const uint8_t arb_cmd[] = { 0x31, 0x00, 0xf0, 0xff, 0x03, 0x08, 0x00, 0x00 };
	static const uint8_t reset_cmd[] = { 0x31, 0x00, 0xf1, 0xff, 0x01, 0x03 };
	static const uint8_t tme_sel_cmd[] = { 0x31, 0x00, 0xf0, 0xff, 0x03, 0x08, 0x03, 0x00 };
	static const uint8_t tme_ver_cmd[] = { 0x31, 0x00, 0xf0, 0xff, 0x02, 0x05, 0x03 };
	static const uint8_t act_bt_cmd[] = { 0x31, 0x00, 0xf1, 0xff, 0x03, 0x00, 0x01, 0x01 };
	static const uint8_t hci_reset[] = { 0x01, 0x03, 0x0c, 0x00 };
	static const uint8_t hci_local_ver[] = { 0x01, 0x01, 0x10, 0x00 };
	static const uint8_t hci_read_bd[] = { 0x01, 0x09, 0x10, 0x00 };
	uint8_t ev[520], st = 0xffu;
	unsigned len = 0;

	if (!annibale_bt_uart_config_mode(16, true)) {
		return false;
	}
	bt_peri_ibs_enabled = true;
	bt_peri_ibs_sleeping = false;
	bt_peri_notified = 0;
	if (!bt_peri_wake()) {
		return false;
	}
	if (!bt_peri_send(ver_cmd, sizeof(ver_cmd)) ||
	    !bt_peri_expect("getver", 0xfff0u, 5u, 0u, false, ev, sizeof(ev), 2000, &st, &len) ||
	    st != 0 || len < 24u) {
		return false;
	}
	uint32_t product = bt_peri_le32(ev + 12);
	uint16_t patch = bt_peri_le16(ev + 16);
	uint16_t rom = bt_peri_le16(ev + 18);
	uint32_t soc = bt_peri_le32(ev + 20);

	chip.product = product;
	chip.patch = patch;
	chip.rom = rom;
	chip.soc = soc;
	uint32_t soc_ver = chip.soc << 16 | chip.rom;
	chip.rom_ver = (uint8_t)(((soc_ver & 0xf00u) >> 4) | (soc_ver & 0xfu));
	bt_say("bt: WCN7861 PERI GET_VERSION PASSED! status=%#x product=%#x patch=%#x rom=%#x soc_id=%#x\n",
	    st, product, patch, rom, soc);
	if (!full) {
		if (bt_peri_send(arb_cmd, sizeof(arb_cmd)) &&
		    bt_peri_expect("arbitrate", 0xfff0u, 8u, 0u, false, ev, sizeof(ev), 2000, &st, &len)) {
			bt_say("bt: WCN7861 PERI ARBITRATE status=%#x (0=needs_fw, 0x17=patched)\n", st);
		}
		annibale_bt_uart_status("peri answered");
		return true;
	}
	/* Step 1: switch PERI UART from 115200 to 8 Mbps with manual RFR hold */
	annibale_bt_uart_flow_control(false);
	if (!bt_peri_send(baud_cmd, sizeof(baud_cmd))) {
		return false;
	}
	ms(20);
	if (!annibale_bt_uart_set_baud_8m()) {
		return false;
	}
	annibale_bt_uart_flow_control(true);
	if (!bt_peri_expect("baud8m", 0xfff1u, 2u, 0u, false, ev, sizeof(ev), 2000, &st, &len) ||
	    (st != 1u && st != 0u)) {
		bt_say("bt: PERI baud 8M failed (st=%#x)\n", st);
		annibale_bt_uart_status("baud8m failed");
		return false;
	}
	bt_say("bt: WCN7861 PERI 8 Mbps ACK PASSED! (st=%#x)\n", st);
	/* Step 2: arbitrate + PERI firmware/NVM + PERI reset */
	if (!bt_peri_send(arb_cmd, sizeof(arb_cmd)) ||
	    !bt_peri_expect("arbitrate", 0xfff0u, 8u, 0u, false, ev, sizeof(ev), 2000, &st, &len)) {
		return false;
	}
	bt_say("bt: PERI ARBITRATE status=%#x\n", st);
	if (st == 0u) {
		if (!bt_peri_download("brhperifw20.tlv", false, false) ||
		    !bt_peri_download("brhperinv20.bin", true, false)) {
			return false;
		}
		bt_peri_notified &= ~(1u << 1);
		if (!bt_peri_send(reset_cmd, sizeof(reset_cmd)) ||
		    !bt_peri_expect("peri_reset", 0xfff1u, 3u, 0u, false, ev, sizeof(ev), 3000, &st, &len) ||
		    st != 0u || !bt_peri_wait_notif("peri_reset", 1u, 3000)) {
			bt_say("bt: PERI reset failed (st=%#x)\n", st);
			return false;
		}
		bt_say("bt: WCN7861 PERI RESET + NOTIF PASSED!\n");
	} else if (st != 0x17u) {
		bt_say("bt: PERI ARBITRATE unexpected status %#x\n", st);
		return false;
	}
	/* Step 3: TME-L select + version + tmel_peach_20.elf */
	if (!bt_peri_wake()) {
		return false;
	}
	if (!bt_peri_send(tme_sel_cmd, sizeof(tme_sel_cmd)) ||
	    !bt_peri_expect("tme_sel", 0xfff0u, 8u, 3u, false, ev, sizeof(ev), 2000, &st, &len)) {
		return false;
	}
	bt_say("bt: TME-L SELECT status=%#x\n", st);
	if (st == 0u || st == 0x17u) {
		bool tme_patched = (st == 0x17u);
		uint8_t vst = 0xffu;

		if (!bt_peri_send(tme_ver_cmd, sizeof(tme_ver_cmd)) ||
		    !bt_peri_expect("tme_ver", 0xfff0u, 5u, 3u, false, ev, sizeof(ev), 2000, &vst, &len) ||
		    vst != 0u) {
			bt_say("bt: TME-L GET_VERSION failed (st=%#x)\n", vst);
			return false;
		}
		if (!tme_patched) {
			bt_peri_notified &= ~(1u << 2);
			if (!bt_peri_download("tmel_peach_20.elf", false, true) ||
			    !bt_peri_wait_notif("tmel_done", 2u, 3000)) {
				return false;
			}
			bt_say("bt: WCN7861 TME-L LOAD + NOTIF PASSED!\n");
		}
	} else if (st != 5u && st != 6u) {
		bt_say("bt: TME-L SELECT unexpected status %#x\n", st);
		return false;
	}
	/* Step 4: activate BT subsystem */
	bt_peri_notified &= ~(1u << 3);
	if (!bt_peri_send(act_bt_cmd, sizeof(act_bt_cmd)) ||
	    !bt_peri_expect("act_bt", 0xfff1u, 0u, 0u, true, ev, sizeof(ev), 3000, &st, &len)) {
		return false;
	}
	if (st == 0u) {
		if (!bt_peri_wait_notif("bt_active", 3u, 3000)) {
			return false;
		}
	} else if (st != 0x17u) {
		bt_say("bt: ACTIVATE BT failed (st=%#x)\n", st);
		return false;
	}
	bt_say("bt: WCN7861 ACTIVATE BT PASSED! (st=%#x)\n", st);
	/* Step 5: standard EDL version, board id, BT firmware/NVM, HCI reset */
	if (!bt_peri_wake()) {
		return false;
	}
	uint16_t rom_patch = 0, new_patch = 0;

	if (!bt_peri_edl_getver("bt_rom_ver", &rom_patch)) {
		return false;
	}
	uint16_t bid = bt_peri_edl_get_bid();

	chip.board = bid;
	const char *chosen_nvm = "brhbtnv20.bin";
	char nvm_name[32];

	if (bid != 0u && bid != 0xffffu) {
		uint64_t dummy_sz = 0;

		snprintf(nvm_name, sizeof(nvm_name), "brhbtnv20.b%02x", bid & 0xffu);
		if (annibale_image_file("fw", nvm_name, &dummy_sz, NULL) != NULL) {
			chosen_nvm = nvm_name;
		}
	}
	strlcpy(nvm_used, chosen_nvm, nvm_size);
	uint8_t bd_addr[6] = { 0 };

	AnnibaleBTGetAddress(bd_addr);
	uint8_t bd_le[6];

	for (unsigned k = 0; k < 6; k++) {
		bd_le[k] = bd_addr[5 - k];
	}
	if (!bt_peri_hci_download("brhbtfw20.tlv", false, NULL) ||
	    !bt_peri_hci_download(chosen_nvm, true, bd_le)) {
		return false;
	}
	if (!bt_peri_send(hci_reset, sizeof(hci_reset)) ||
	    !bt_peri_hci_expect_cc("hci_reset", 0x0c03u, -1, ev, sizeof(ev), 3000, &len) || ev[6] != 0u) {
		bt_say("bt: post-FW HCI_Reset failed\n");
		return false;
	}
	bt_say("bt: WCN7861 post-FW HCI_Reset PASSED!\n");
	/* Step 6: verify live version, local version, BD_ADDR */
	if (!bt_peri_edl_getver("bt_fw_ver", &new_patch)) {
		return false;
	}
	if (!bt_peri_send(hci_local_ver, sizeof(hci_local_ver)) ||
	    !bt_peri_hci_expect_cc("local_ver", 0x1001u, -1, ev, sizeof(ev), 2000, &len) ||
	    len < 15u || ev[6] != 0u) {
		bt_say("bt: HCI_Read_Local_Version failed\n");
		return false;
	}
	bt_say("bt: HCI Local Version: hci=%u rev=%#x lmp=%u mfr=%#x sub=%#x\n",
	    ev[7], bt_peri_le16(ev + 8), ev[10], bt_peri_le16(ev + 11), bt_peri_le16(ev + 13));
	uint32_t manufacturer = bt_peri_le16(ev + 11);
	if (!bt_peri_send(hci_read_bd, sizeof(hci_read_bd)) ||
	    !bt_peri_hci_expect_cc("read_bd", 0x1009u, -1, ev, sizeof(ev), 2000, &len) ||
	    len < 13u || ev[6] != 0u) {
		bt_say("bt: HCI_Read_BD_ADDR failed\n");
		return false;
	}
	bt_say("bt: WCN7861 LIVE BD_ADDR %02x:%02x:%02x:%02x:%02x:%02x (patch %#x -> %#x)\n",
	    ev[12], ev[11], ev[10], ev[9], ev[8], ev[7], rom_patch, new_patch);
	for (unsigned i = 0; i < 6; i++) {
		addr_out[i] = ev[12 - i];
	}
	bt_peri_wake();
	if (rom_patch_out) {
		*rom_patch_out = rom_patch;
	}
	if (manufacturer_out) {
		*manufacturer_out = manufacturer;
	}
	return true;
}

static bool
bt_peri_run(uint32_t steps)
{
	uint8_t addr[6] = { 0 };
	char nvm_used[32] = "";
	uint16_t rom_patch = 0;
	uint32_t manufacturer = 0;

	if (steps < 2) {
		bt_say("bt: end after step 1\n");
		return true;
	}
	if (steps == 2) {
		if (!bt_peri_bringup(false, addr, nvm_used, sizeof(nvm_used), &rom_patch, &manufacturer)) {
			return false;
		}
		bt_say("bt: end after step 2\n");
		return true;
	}
	if (!bt_peri_bringup(true, addr, nvm_used, sizeof(nvm_used), &rom_patch, &manufacturer)) {
		return false;
	}
	if (steps >= 4) {
		annibale_bt_ios_serve(addr);
		bt_say("bt: done: ROM %02x board %#x, brhbtfw20.tlv + %s, address %02x:%02x:%02x:%02x:%02x:%02x, "
		    "manufacturer %#x, handed to bluetoothd\n", chip.rom_ver, chip.board, nvm_used,
		    addr[0], addr[1], addr[2], addr[3], addr[4], addr[5], manufacturer);
		return true;
	}
	uint32_t devices = le_scan();

	bt_say("bt: done: ROM %02x board %#x, brhbtfw20.tlv + %s, address %02x:%02x:%02x:%02x:%02x:%02x, "
	    "manufacturer %#x, %u LE devices in %u s\n", chip.rom_ver, chip.board, nvm_used,
	    addr[0], addr[1], addr[2], addr[3], addr[4], addr[5], manufacturer, devices, SCAN_SECONDS);
	return true;
}
