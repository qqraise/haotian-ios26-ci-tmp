#!/usr/bin/env python3
"""Host simulation of the WCN7861/Peach PERI + 8 Mbps + H4 bring-up path.

Usage: test_peri.py <kernel-tree>     (sensor-wifi overlay applied, optional bt apply)
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_apply_kernel as old
from apply_kernel import bt_hci, bt_private, bt_uart, mhi_power_bt

MODEL = r'''
/* ---- WCN7861 PERI simulator ---- */
static uint32_t device, want_baud;
static char said[131072], asked[8192], order[8192];
static uint32_t baud = 115200;
static uint8_t rx[8192];
static uint32_t rx_n;
static unsigned getver_calls, edl_getver_calls, download_pieces, hci_download_pieces;
static uint8_t fw_generic[64], fw_nvm[50], fw_nvm_b[50];

static void
fill_nvm(uint8_t *p, size_t n)
{
	memset(p, 0, n);
	assert(n == 50);
	p[0] = 2;
	uint32_t len = (uint32_t)n - 4u;
	p[1] = (uint8_t)len; p[2] = (uint8_t)(len >> 8); p[3] = (uint8_t)(len >> 16);
	/* tag 2 (BD_ADDR): 12-byte header + 6 data bytes */
	uint32_t off = 4;
	p[off] = 2; p[off + 1] = 0; p[off + 2] = 6; p[off + 3] = 0;
	memset(p + off + 12, 0x55, 6);
	off += 12 + 6;
	/* tag 17 (HCI transport): 12-byte header + 2 data bytes */
	p[off] = 17; p[off + 1] = 0; p[off + 2] = 2; p[off + 3] = 0;
	off += 12 + 2;
	/* tag 27 (IBS/deep sleep): 12-byte header + 2 data bytes */
	p[off] = 27; p[off + 1] = 0; p[off + 2] = 2; p[off + 3] = 0;
}

static void
push(const void *data, unsigned n)
{
	assert(rx_n + n <= sizeof(rx));
	memcpy(rx + rx_n, data, n);
	rx_n += n;
}

static void
push_byte(uint8_t b)
{
	push(&b, 1);
}

static void
push_peri(uint16_t op, uint8_t sub, uint8_t ss, bool with_ss, uint8_t status,
	const uint8_t *extra, unsigned extra_len)
{
	uint8_t f[128];
	unsigned total = 4 + 7 + (with_ss ? 1u : 0u) + extra_len;
	memset(f, 0, sizeof(f));
	assert(total <= sizeof(f));
	f[0] = 0x34; f[1] = 0; f[2] = 0xff; f[3] = (uint8_t)(total - 4);
	f[4] = 0xf0; f[5] = 1; f[6] = 0; f[7] = (uint8_t)op; f[8] = (uint8_t)(op >> 8);
	f[9] = status; f[10] = sub;
	if (with_ss) f[11] = ss;
	if (extra_len) memcpy(f + 11 + (with_ss ? 1u : 0u), extra, extra_len);
	push(f, total);
}

static void
push_notif(uint8_t hi, uint8_t a, uint8_t b)
{
	uint8_t f[8] = { 0x34, 0, 0xff, 4, 0xf0, hi, a, b };
	push(f, sizeof(f));
}

static void
push_cc(uint16_t op, const uint8_t *params, unsigned plen)
{
	uint8_t e[128];
	assert(plen + 6u <= sizeof(e));
	e[0] = 4; e[1] = 0x0e; e[2] = (uint8_t)(3 + plen);
	e[3] = 1; e[4] = (uint8_t)op; e[5] = (uint8_t)(op >> 8);
	memcpy(e + 6, params, plen);
	push(e, 6 + plen);
}

static uint16_t
le16(const uint8_t *p)
{
	return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

int PE_parse_boot_argn(const char *name, void *out, unsigned size)
{
	uint32_t v = strcmp(name, "bt") == 0 ? 3 :
	    strcmp(name, "pcie_bt_en") == 0 ? 1 :
	    strcmp(name, "bt_peri") == 0 ? 1 :
	    strcmp(name, "bt_baud") == 0 ? want_baud : 0;
	assert(size == 4);
	if (v == 0) return 0;
	memcpy(out, &v, 4);
	return 1;
}
kern_return_t thread_terminate(thread_t t) { (void)t; return 0; }
uint32_t mhi_pcie_radio_device(void) { return device; }
int mhi_pcie_say(const char *format, ...)
{
	va_list list; size_t n = strlen(said);
	va_start(list, format); vsnprintf(said + n, sizeof(said) - n, format, list); va_end(list);
	return 0;
}
void AnnibaleBTGetAddress(uint8_t out[6]) { memcpy(out, "\x02\x11\x22\x33\x44\x55", 6); }
void annibale_bt_ios_serve(const uint8_t a[6]) { (void)a; }
void annibale_bt_ios_ended(void) {}

const uint8_t *
annibale_image_file(const char *dir, const char *name, uint64_t *size, int *disk)
{
	(void)disk;
	assert(strcmp(dir, "fw") == 0);
	strcat(asked, name);
	strcat(asked, " ");
	if (!strcmp(name, "brhperifw20.tlv") || !strcmp(name, "tmel_peach_20.elf") ||
	    !strcmp(name, "brhbtfw20.tlv")) {
		*size = sizeof(fw_generic);
		return fw_generic;
	}
	if (!strcmp(name, "brhperinv20.bin") || !strcmp(name, "brhbtnv20.bin")) {
		*size = sizeof(fw_nvm);
		return fw_nvm;
	}
	if (!strcmp(name, "brhbtnv20.b02")) {
		*size = sizeof(fw_nvm_b);
		return fw_nvm_b;
	}
	return NULL;
}

/* ---- UART model ---- */
bool annibale_bt_uart_open(void) { return true; }
bool annibale_bt_uart_config_mode(uint32_t o, bool peri)
{
	assert(o == 16 && peri);
	strcat(order, "peri-config ");
	baud = 115200;
	return true;
}
bool annibale_bt_uart_config(uint32_t o) { (void)o; return true; }
uint32_t annibale_bt_uart_get_baud(void) { return baud; }
bool annibale_bt_uart_set_baud(uint32_t b) { baud = b; strcat(order, "host-rate "); return true; }
bool annibale_bt_uart_set_baud_8m(void) { baud = 8000000; strcat(order, "baud8m "); return true; }
void annibale_bt_uart_flow_control(bool on) { strcat(order, on ? "flow-on " : "flow-off "); }
void annibale_bt_uart_rfr_hold(bool hold) { strcat(order, hold ? "rfr-hold " : "rfr-auto "); }
uint32_t annibale_bt_uart_poll(void) { return 0; }
const uint8_t *annibale_bt_uart_rx(uint32_t *n) { *n = rx_n; return rx; }
void annibale_bt_uart_take(uint32_t n) { assert(n <= rx_n); memmove(rx, rx + n, rx_n - n); rx_n -= n; }
void annibale_bt_uart_status(const char *w) { (void)w; }
void annibale_bt_hex(const char *w, const uint8_t *d, uint32_t n) { (void)d; (void)n; strcat(said, w); strcat(said, "\n"); }

bool
annibale_bt_uart_write(const uint8_t *d, uint32_t n)
{
	if (n == 1 && d[0] == 0xfd) {
		push_byte(0xfc);
		strcat(order, "wake ");
		return true;
	}
	if (n >= 6 && d[0] == 0x31u) {
		uint16_t op = (uint16_t)d[2] | ((uint16_t)d[3] << 8);
		uint8_t sub = d[5];

		if (op == 0xfff0u && sub == 5) {
			uint8_t extra[12] = { 0x21, 0, 0, 0, 0x50, 0x6d, 0x00, 0x02,
			    0x00, 0x02, 0x21, 0x40 };
			push_peri(op, sub, d[6], true, 0, extra, sizeof(extra));
			getver_calls++;
			strcat(order, "getver ");
		} else if (op == 0xfff1u && sub == 2) {
			assert(d[6] == 0x15);
			push_peri(op, sub, 0, false, 1, NULL, 0);
			strcat(order, "baud-cmd ");
		} else if (op == 0xfff0u && sub == 8) {
			push_peri(op, sub, d[6], true, 0, NULL, 0);
			strcat(order, d[6] == 3 ? "tme-select " : "arbitrate ");
		} else if (op == 0xfff1u && sub == 3) {
			push_peri(op, sub, 0, false, 0, NULL, 0);
			push_notif(3, 0, 0);
			strcat(order, "peri-reset ");
		} else if (op == 0xfff0u && sub == 6) {
			uint8_t ss = d[6];
			push_peri(op, sub, ss, true, 0, NULL, 0);
			if (ss == 3) push_notif(3, 0, 3);
			download_pieces++;
			strcat(order, ss == 3 ? "download-tmel " : "download-peri ");
		} else if (op == 0xfff1u && sub == 0) {
			push_peri(op, sub, 0, false, 0, NULL, 0);
			push_notif(2, 1, 1);
			strcat(order, "activate ");
		} else {
			assert(0 && "unexpected PERI command");
		}
		return true;
	}
	if (n >= 4 && d[0] == 1) {
		uint16_t op = (uint16_t)d[1] | ((uint16_t)d[2] << 8);

		if (op == 0xfc00u) {
			uint8_t sub = d[4];
			if (sub == 0x19) {
				uint8_t params[15] = { 0 };
				params[0] = 0;
				params[1] = 0x19;
				params[3] = 0x21; params[4] = 0; params[5] = 0; params[6] = 0;
				uint16_t patch = edl_getver_calls > 0 ? 0x80ab : 0x6d50;
				edl_getver_calls++;
				params[7] = (uint8_t)patch; params[8] = (uint8_t)(patch >> 8);
				params[9] = 0x00; params[10] = 0x02;
				params[11] = 0x00; params[12] = 0x02; params[13] = 0x21; params[14] = 0x40;
				push_cc(op, params, sizeof(params));
				getver_calls++;
				strcat(order, "edl-getver ");
			} else if (sub == 0x20) {
				uint8_t params[5] = { 0, 0x20, 0x02, 0x02, 0x02 };
				push_cc(op, params, sizeof(params));
				strcat(order, "edl-bid ");
			} else if (sub == 0x1e) {
				uint8_t params[2] = { 0, 0x1e };
				assert(d[3] == n - 4 && d[5] == n - 6);
				push_cc(op, params, sizeof(params));
				hci_download_pieces++;
				strcat(order, "hci-download ");
			} else {
				assert(0 && "unexpected EDL subcommand");
			}
			return true;
		}
		if (op == 0x0c03u) {
			uint8_t params[1] = { 0 };
			push_cc(op, params, sizeof(params));
			strcat(order, "hci-reset ");
			return true;
		}
		if (op == 0x1001u) {
			uint8_t params[9] = { 0, 14, 0xab, 0x80, 14, 0x1d, 0, 0, 0 };
			push_cc(op, params, sizeof(params));
			strcat(order, "read-local-ver ");
			return true;
		}
		if (op == 0x1009u) {
			uint8_t params[7] = { 0, 0x55, 0x44, 0x33, 0x22, 0x11, 0x02 };
			push_cc(op, params, sizeof(params));
			strcat(order, "read-bdaddr ");
			return true;
		}
		if (op == 0x0c01u || op == 0x200bu) {
			uint8_t params[1] = { 0 };
			push_cc(op, params, sizeof(params));
			return true;
		}
		if (op == 0x200cu) {
			uint8_t params[1] = { 0 };
			push_cc(op, params, sizeof(params));
			if (n == 6 && d[4] == 1) {
				uint8_t report[12] = { 0x02, 1, 0, 1, 0x02, 0x11, 0x22, 0x33, 0x44, 0x55, 0, 0xc0 };
				uint8_t e[3 + sizeof(report)];
				e[0] = 4; e[1] = 0x3e; e[2] = sizeof(report);
				memcpy(e + 3, report, sizeof(report));
				push(e, sizeof(e));
				strcat(order, "le-scan-on ");
			} else {
				strcat(order, "le-scan-off ");
			}
			return true;
		}
		assert(0 && "unexpected H4 command");
	}
	assert(0 && "unexpected UART write");
	return false;
}

int main(int argc, char **argv)
{
	assert(argc == 7);
	device = (uint32_t)strtoul(argv[1], NULL, 0);
	assert(device == 0x110e);
	assert(!strcmp(argv[6], "peri"));
	for (unsigned i = 0; i < sizeof(fw_generic); i++) fw_generic[i] = (uint8_t)(i + 1);
	fill_nvm(fw_nvm, sizeof(fw_nvm));
	fill_nvm(fw_nvm_b, sizeof(fw_nvm_b));
	annibale_bt_start();
	fprintf(stderr, "%s", said);
	printf("asked %s\n", asked);
	printf("order %s\n", order);
	printf("getver %u download %u hci-download %u baud %u\n",
	    getver_calls, download_pieces, hci_download_pieces, baud);
	printf("%s\n", strstr(said, "bt: done:") && strstr(said, "LE devices in 10 s") ? "done" : "NOT DONE");
	return 0;
}
'''


def build(directory, source):
    (directory / "dev/annibale").mkdir(parents=True)
    (directory / "dev/mhi").mkdir()
    for name, body in old.STUBS.items():
        path = directory / "stub" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    base = source.parents[1]
    private = bt_private((base / "annibale/annibale_bt_private.h").read_text(encoding="utf-8"))
    (directory / "dev/annibale/annibale_bt_private.h").write_text(private, encoding="utf-8")
    mhi_private = (base / "mhi/mhi_pcie_private.h").read_text(encoding="utf-8")
    if "mhi_pcie_radio_device" not in mhi_private:
        mhi_private = mhi_private.replace("uint32_t mhi_pcie_msi_status(unsigned g);",
            "uint32_t mhi_pcie_msi_status(unsigned g);\nuint32_t mhi_pcie_radio_device(void);", 1)
    (directory / "dev/mhi/mhi_pcie_private.h").write_text(mhi_private, encoding="utf-8")
    (directory / "dev/annibale/annibale_bt_peri.inc").write_text(
        Path(__file__).with_name("annibale_bt_peri.inc").read_text(encoding="utf-8"), encoding="utf-8")
    body = bt_hci(source.read_text(encoding="utf-8"))
    assert body == bt_hci(body), "not idempotent"
    test = directory / "dev/annibale/test_peri.c"
    test.write_text(old.PRELUDE + body + MODEL)
    binary = directory / "test_peri"
    subprocess.run(["clang", "-std=gnu17", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-Wno-unused-function", "-fsanitize=address,undefined", "-I", str(directory / "stub"),
                    str(test), "-o", str(binary)], check=True)
    return binary


def main():
    source = Path(sys.argv[1]) / "xnu/files/bsd/dev/annibale/annibale_bt_hci.c"
    with tempfile.TemporaryDirectory() as name:
        binary = build(Path(name), source)
        result = subprocess.run([str(binary), "0x110e", "elf", "0", "unused", "unused", "peri"],
                                check=True, capture_output=True, text=True)
        if os.environ.get("VERBOSE"):
            print(result.stderr)
            print(result.stdout)
        lines = result.stdout.splitlines()
        assert lines[0].startswith("asked ") and lines[1].startswith("order "), lines
        asked = lines[0].split()[1:]
        for name in ("brhperifw20.tlv", "brhperinv20.bin", "tmel_peach_20.elf",
                     "brhbtfw20.tlv", "brhbtnv20.b02"):
            assert name in asked, (name, asked)
        order = lines[1].split()[1:]
        for expected in ("peri-config", "wake", "getver", "rfr-hold", "baud-cmd", "baud8m", "rfr-auto", "arbitrate",
                         "download-peri", "peri-reset", "tme-select", "download-tmel",
                         "activate", "edl-getver", "hci-download", "hci-reset",
                         "read-local-ver", "read-bdaddr", "le-scan-on", "le-scan-off"):
            assert expected in order, (expected, order)
        assert lines[2].endswith("baud 8000000"), lines
        assert lines[3] == "done", lines
    tree = Path(sys.argv[1])
    files = {
        "annibale_bt_uart.c": (tree / "xnu/files/bsd/dev/annibale/annibale_bt_uart.c", bt_uart, (
            "pins_mode(bool peri)", "PIN_PULL_DOWN", "annibale_bt_uart_config_mode",
            "peri && rx_depth > 4", "peri ? 220 : 10 * 16", '#include "annibale_bt_uart_peri.inc"')),
        "mhi_pcie_power.c": (tree / "xnu/files/bsd/dev/mhi/mhi_pcie_power.c", mhi_power_bt, (
            "ANNIBALE_BT_POWER", "haotian_wcn_sw_pins", "haotian_board()",
            "delay_for_interval(150, NSEC_PER_MSEC)", "PIN_IO(18)")),
    }
    for name, (path, transform, required) in files.items():
        original = path.read_text(encoding="utf-8")
        transformed = transform(original)
        assert transformed == transform(transformed), f"{name} not idempotent"
        for marker in required:
            assert marker in transformed, (name, marker)
    peri_inc = (Path(__file__).with_name("annibale_bt_uart_peri.inc")).read_text(encoding="utf-8")
    for marker in ("annibale_bt_uart_set_baud_8m", "annibale_bt_uart_rfr_hold", "GCC_QUP2_S6_RCG",
                   "BT_BAUD_8M", "128000000u", "SE_GENI_S_CMD_CTRL"):
        assert marker in peri_inc, marker
    print("PASS WCN7861 PERI + 8 Mbps + TME-L + H4/EDL bring-up and LE scan (host simulator)")
    print("PASS WCN7861 UART pins/watermarks/8 Mbps clock and haotian BT_EN pin sequencing transforms")


if __name__ == "__main__":
    main()
