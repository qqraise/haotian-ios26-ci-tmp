#!/usr/bin/env python3
"""Run the kernel's own Bluetooth bring-up (annibale_bt_hci.c, transformed) against a simulated controller.

usage: test_apply_kernel.py <kernel-tree>     (sensor-wifi's overlay applied; this one applied or not)

The whole C file is compiled for the host with stub kernel headers; the UART is a small model of the chip that
answers Qualcomm's EDL and the HCI commands and records what it was sent. Checked for haotian's WCN7860 and for
the K90's WCN7850: the files asked for, the bytes of the rampatch, and the order of the rate change.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

from apply_kernel import bt_hci, bt_private

STUBS = {
    "kern/clock.h": "",
    "kern/thread.h": "",
    "mach/mach_types.h": "",
    "libkern/libkern.h": "",
    "pexpert/pexpert.h": "",
    "sys/sysctl.h": "",
}

PRELUDE = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int kern_return_t; typedef void *thread_t; typedef int wait_result_t; typedef unsigned long vm_offset_t;
#define KERN_SUCCESS 0
#ifndef __unused
#define __unused __attribute__((unused))
#endif
#define NSEC_PER_MSEC 1000000ull
#define NSEC_PER_USEC 1000ull
#define NSEC_PER_SEC 1000000000ull
#ifndef __printflike
#define __printflike(a, b) __attribute__((format(printf, a, b)))
#endif
#define SYSCTL_DECL(x) struct sysctl_decl_stub
#define SYSCTL_UINT(...) struct sysctl_uint_stub
static uint64_t now = 1;
static uint64_t mach_absolute_time(void) { return now += 1000; }
static void nanoseconds_to_absolutetime(uint64_t ns, uint64_t *out) { *out = ns; }
static void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out = t; }
static void delay_for_interval(uint32_t n, uint64_t unit) { now += n * unit; }
static int PE_parse_boot_argn(const char *name, void *out, unsigned size);
static thread_t current_thread(void) { return 0; }
static void thread_deallocate(thread_t t) { (void)t; }
static int kernel_thread_start(void (*f)(void *, wait_result_t), void *p, thread_t *t) { (void)t; f(p, 0); return 0; }
static size_t bt_strlcpy(char *d, const char *s, size_t n) { snprintf(d, n, "%s", s); return strlen(s); }
#define strlcpy bt_strlcpy
'''

MODEL = r'''
/* ---- the machine around it ---- */
static uint32_t device, want_baud;
static char said[65536], asked[4096], order[4096];
static uint32_t baud = 115200;
static uint8_t patch_file[4 * 243 + 100], nvm_file[4 + 12 + 2 + 12 + 6], got_patch[8192], got_nvm[256];
static uint32_t got_patch_n, got_nvm_n;
static bool elf, peripheral_told;
static const char *patch_name, *nvm_name;

static int PE_parse_boot_argn(const char *name, void *out, unsigned size)
{
	uint32_t v = strcmp(name, "bt") == 0 ? 3 : strcmp(name, "pcie_bt_en") == 0 ? 1 : strcmp(name, "bt_baud") == 0 ? want_baud : 0;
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
const uint8_t *annibale_image_file(const char *dir, const char *name, uint64_t *size, int *disk)
{
	(void)disk; assert(strcmp(dir, "fw") == 0);
	strcat(asked, name); strcat(asked, " ");
	if (strcmp(name, patch_name) == 0) { *size = sizeof(patch_file); return patch_file; }
	if (strcmp(name, nvm_name) == 0) { *size = sizeof(nvm_file); return nvm_file; }
	return NULL;
}

/* ---- the chip ---- */
static uint8_t rx[4096]; static uint32_t rx_n;
bool annibale_bt_uart_open(void) { return true; }
bool annibale_bt_uart_config(uint32_t o) { (void)o; return true; }
bool annibale_bt_uart_config_mode(uint32_t o, bool peri) { (void)o; (void)peri; return true; }
bool annibale_bt_uart_set_baud_8m(void) { baud = 8000000; return true; }
uint32_t annibale_bt_uart_get_baud(void) { return baud; }
bool annibale_bt_uart_set_baud(uint32_t b) { baud = b; strcat(order, "host-rate "); return true; }
void annibale_bt_uart_flow_control(bool on) { strcat(order, on ? "flow-on " : "flow-off "); }
void annibale_bt_uart_rfr_hold(bool hold) { strcat(order, hold ? "rfr-hold " : "rfr-auto "); }
uint32_t annibale_bt_uart_poll(void) { return 0; }
const uint8_t *annibale_bt_uart_rx(uint32_t *n) { *n = rx_n; return rx; }
void annibale_bt_uart_take(uint32_t n) { memmove(rx, rx + n, rx_n - n); rx_n -= n; }
void annibale_bt_uart_status(const char *w) { (void)w; }
void annibale_bt_hex(const char *w, const uint8_t *d, uint32_t n) { (void)d; (void)n; strcat(said, w); strcat(said, "\n"); }
static void event(uint16_t op, const uint8_t *ret, uint32_t n)
{
	uint8_t *e = rx + rx_n;
	e[0] = 4; e[1] = 0x0e; e[2] = (uint8_t)(3 + n); e[3] = 1; e[4] = (uint8_t)op; e[5] = (uint8_t)(op >> 8);
	memcpy(e + 6, ret, n); rx_n += 6 + n;
}
bool annibale_bt_uart_write(const uint8_t *d, uint32_t n)
{
	static const uint8_t peri[6] = { 0x31, 0x00, 0xf1, 0xff, 0x02, 0x02 };
	uint8_t r[32] = { 0 };
	uint16_t op;

	if (n == 1 && d[0] == 0xfd) { strcat(order, "wake "); return true; }
	if (n == 7 && memcmp(d, peri, 6) == 0) { assert(d[6] == 0x0e); peripheral_told = true; strcat(order, "peripheral "); return true; }
	assert(n >= 4 && d[0] == 1 && d[3] == n - 4);
	op = (uint16_t)(d[1] | d[2] << 8);
	switch (op) {
	case 0xfc48: strcat(order, "bt-rate "); assert(d[4] == 0x0e); return true;
	case 0xfc00:
		r[1] = d[4];
		if (d[4] == 0x19) {
			static const uint8_t v[12] = { 1, 0, 0, 0, 0, 0, 0x00, 0x02, 0x00, 0x02, 0x10, 0x40 };
			if (baud != 115200 && device == 0x110e && !peripheral_told) return true;   /* the change did not take */
			memcpy(r + 3, v, 12); event(op, r, 15); return true;
		}
		if (d[4] == 0x23) { r[2] = 2; r[3] = 0x02; r[4] = 0x02; event(op, r, 5); return true; }
		if (d[4] == 0x20) { r[2] = 3; memcpy(r + 3, "FW1", 3); event(op, r, 6); return true; }
		assert(d[4] == 0x1e && d[5] == n - 6);
		if (got_patch_n < sizeof(patch_file)) {
			memcpy(got_patch + got_patch_n, d + 6, d[5]); got_patch_n += d[5];
			/* an ELF's pieces go unanswered but for the last (btqca.c) */
			if (!elf || got_patch_n == sizeof(patch_file)) event(op, r, 2);
		} else { memcpy(got_nvm + got_nvm_n, d + 6, d[5]); got_nvm_n += d[5]; event(op, r, 2); }
		return true;
	case 0x1009: memcpy(r + 1, "\x55\x44\x33\x22\x11\x02", 6); event(op, r, 7); return true;
	case 0x1001: r[5] = 0x1d; event(op, r, 9); return true;
	default: event(op, r, 1); return true;
	}
}

int main(int argc, char **argv)
{
	assert(argc == 6);
	device = (uint32_t)strtoul(argv[1], NULL, 0); elf = argv[2][0] == 'e'; want_baud = (uint32_t)strtoul(argv[3], NULL, 0);
	patch_name = argv[4]; nvm_name = argv[5];
	for (unsigned i = 0; i < sizeof(patch_file); i++) patch_file[i] = (uint8_t)(i * 7);
	if (elf) memcpy(patch_file, "\x7f" "ELF", 4); else { patch_file[0] = 1; patch_file[14] = 0; }
	{
		uint32_t len = sizeof(nvm_file) - 4; uint8_t *t = nvm_file + 4;
		nvm_file[0] = 2; nvm_file[1] = (uint8_t)len;
		t[0] = 17; t[2] = 2; t[12] = 0x80; t[13] = 0x11;          /* HCI: in-band sleep on, 3.2 Mbaud */
		t += 14; t[0] = 2; t[2] = 6;                              /* the address */
	}
	annibale_bt_start();
	fprintf(stderr, "%s", said);
	printf("asked %s\norder %s\n", asked, order);
	printf("patch %s\n", got_patch_n == sizeof(patch_file) && memcmp(got_patch, patch_file, sizeof(patch_file)) == 0 ? "whole" : "WRONG");
	printf("nvm %u %02x %02x\n", got_nvm_n, got_nvm[16], got_nvm[17]);
	printf("%s\n", strstr(said, "bt: done:") ? "done" : "NOT DONE");
	return 0;
}
'''


def build(directory, source):
    (directory / "dev/annibale").mkdir(parents=True)
    (directory / "dev/mhi").mkdir()
    for name, body in STUBS.items():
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
    include = Path(__file__).with_name("annibale_bt_peri.inc")
    (directory / "dev/annibale/annibale_bt_peri.inc").write_text(include.read_text(encoding="utf-8"))
    body = bt_hci(source.read_text(encoding="utf-8"))
    assert body == bt_hci(body), "not idempotent"
    test = directory / "dev/annibale/test.c"
    test.write_text(PRELUDE + body + MODEL)
    binary = directory / "test"
    subprocess.run(["clang", "-std=gnu17", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    "-Wno-unused-function", "-fsanitize=address,undefined", "-I", str(directory / "stub"),
                    str(test), "-o", str(binary)], check=True)
    return binary


def run(binary, *arguments):
    result = subprocess.run([str(binary), *arguments], check=True, capture_output=True, text=True)
    if os.environ.get("VERBOSE"):
        print(result.stderr)
    return result.stdout.splitlines()


def main():
    source = Path(sys.argv[1]) / "xnu/files/bsd/dev/annibale/annibale_bt_hci.c"
    with tempfile.TemporaryDirectory() as name:
        binary = build(Path(name), source)

        out = run(binary, "0x110e", "elf", "0", "gngbtfw20.mbn", "gngbtnv20.b0202")
        asked = [x for x in out[0].split()[1:] if x != "brhperifw20.tlv"]
        assert asked[:3] == ["gngbtfw20.mbn", "gngbtnv20.b202", "gngbtnv20.b0202"], out
        assert "hmt" not in out[0] and out[2] == "patch whole" and out[4] == "done", out
        assert out[1].strip() == "order", out       # 115200 all the way: no rate change, no peripheral packet
        assert out[3] == f"nvm {4 + 14 + 18} 00 00", out

        out = run(binary, "0x110e", "elf", "3000000", "gngbtfw20.mbn", "gngbtnv20.bin")
        assert out[1].split()[1:] == ["wake", "peripheral", "flow-off", "bt-rate", "host-rate", "flow-on"], out
        assert out[2] == "patch whole" and out[3].endswith("00 0e") and out[4] == "done", out

        out = run(binary, "0x1107", "tlv", "3000000", "hmtbtfw20.tlv", "hmtnv20.bin")
        assert "gng" not in out[0] and "peripheral" not in out[1], out
        assert out[2] == "patch whole" and out[4] == "done", out

        out = run(binary, "0x110e", "elf", "0", "hmtbtfw20.tlv", "hmtnv20.bin")      # the K90's files only
        assert out[4] == "NOT DONE" and "gngbtfw20.mbn" in out[0], out
    print("PASS the real bring-up: WCN7860 gngbt* ELF patch and peripheral rate packet, WCN7850 unchanged")


if __name__ == "__main__":
    main()
