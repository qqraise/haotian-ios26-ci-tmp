#!/usr/bin/env python3
"""Run the real, transformed supply votes and WLAN PDC messages of mhi_pcie_power.c for both boards.

usage: test_peach_power.py <pinned-kernel-tree>

Checked against haotian's own device tree (../wifi-peach-20261215/evidence/cnss-peach-node.dts, and haotian.dtb
for which regulator each phandle is): the votes lie in the card's ranges, S1D -- no supply of the card there --
is never voted, and AOP is sent that node's qcom,pdc_init_table and nothing of the K90's.
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from apply_kernel import mhi_power

HERE = Path(__file__).resolve().parent
# the node's supplies by phandle (haotian.dtb, rsc@16500000: regulator-pm-v8d-s4 and so on)
PHANDLES = {"0x400": "smpd4", "0x404": "smpf5", "0x40a": "smpg3", "0x40f": "smpi7", "0x407": "ldof2",
            "0x408": "ldof3", "0x41d": "ldok6"}

PRELUDE = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uintptr_t vm_offset_t;
static uint32_t haotian;
static unsigned aop_messages;
static int PE_parse_boot_argn(const char *name, void *out, unsigned size)
{
	assert(size == 4);
	if (strcmp(name, "fb_haotian") == 0 && haotian) { memcpy(out, &haotian, 4); return 1; }
	return 0;
}
#define VRM_VOLTAGE 0
#define VRM_ENABLE 4
#define VRM_MODE 8
#define VRM_MODE_LDO_HPM 7
#define CMD_DB_VRM 4
#define XO_NAME "rfclka1"
#define VRM_CLOCK_ENABLE 4
static const char *names[16]; static unsigned name_count;
static uint32_t rpmh_address(const char *name) { names[name_count] = name; return 0x40000u + 0x100u * name_count++; }
static bool annibale_rpmh_tcs_send_fixed(uint32_t tcs, const uint32_t *address, const uint32_t *data, unsigned n, bool w)
{
	(void)tcs; (void)w;
	unsigned i = (address[0] - 0x40000u) / 0x100u;
	assert(i < name_count);
	if (strcmp(names[i], XO_NAME) != 0) { assert(n >= 2 && data[1] == 1); printf("VOTE %s %u\n", names[i], data[0]); }
	return true;
}
static uint8_t ram[0x400]; static uint32_t box_at = 0x100;
static uint32_t rd(vm_offset_t a) { uint32_t v; memcpy(&v, (void *)a, 4); return v; }
static void wr(vm_offset_t a, uint32_t v) { memcpy((void *)a, &v, 4); }
static void aop_ring(void) { printf("AOP %s\n", (char *)ram + box_at + 4); aop_messages++; wr((vm_offset_t)ram + box_at, 0); }
static bool poll(vm_offset_t r, uint32_t m, uint32_t v, uint32_t s, uint32_t l, const char *w)
{ (void)s; (void)l; (void)w; return (rd(r) & m) == v; }
static size_t test_strlcpy(char *d, const char *s, size_t n) { assert(strlen(s) < n); strcpy(d, s); return strlen(s); }
#define strlcpy test_strlcpy
#define QMP_MESSAGE 64
static uint32_t aop_open(void);
'''

MAIN = r'''
static uint32_t aop_open(void) { aoss = (vm_offset_t)ram; (void)ipcc; return box_at; }
int main(int argc, char **argv)
{
	uint32_t found[sizeof(supplies) / sizeof(supplies[0])], xo;

	(void)argv;
	haotian = argc > 1;
	assert(supplies_found(found, &xo) && supplies_on(found, xo));
	aop_pdc();
	return 0;
}
'''


def extract(text, signature):
    start = text.index(signature)
    pos = text.index("{", start) + 1
    depth = 1
    while depth:
        depth += (text[pos] == "{") - (text[pos] == "}")
        pos += 1
    return text[start:pos] + ("" if text[pos] != ";" else ";") + "\n"


def votes(binary, *arguments):
    out = subprocess.run([str(binary), *arguments], check=True, capture_output=True, text=True).stdout
    return ({m[0]: int(m[1]) for m in re.findall(r"^VOTE (\w+) (\d+)$", out, re.M)},
            re.findall(r"^AOP (.*)$", out, re.M), out)


def main():
    source = (Path(sys.argv[1]) / "xnu/files/bsd/dev/mhi/mhi_pcie_power.c").read_text(encoding="utf-8")
    text = mhi_power(source)
    assert text == mhi_power(text), "not idempotent"
    table = text.index("static const struct supply {")
    parts = [text[table:text.index("};\n", table) + 3]]
    parts += [extract(text, signature) for signature in (
        "static bool\nhaotian_board(void)", "static bool\nsupply_used(", "static bool\nsupplies_found(",
        "static bool\nsupplies_on(", "static const char *const pdc_messages[]",
        "static const char *const haotian_pdc_messages[]")]
    parts += ["static vm_offset_t aoss, ipcc;\n", extract(text, "static void\naop_pdc(void)")]

    node = (HERE / "../wifi-peach-20261215/evidence/cnss-peach-node.dts").read_text(encoding="utf-8")
    ranges = {}
    for rail in re.findall(r"(vdd-wlan[\w-]*)-supply", node):
        phandle = re.search(rf"\b{rail}-supply = <(0x[0-9a-f]+)>", node)[1]
        low, high = re.search(rf"qcom,{rail}-config = <(0x[0-9a-f]+) (0x[0-9a-f]+)", node).groups()
        ranges[PHANDLES[phandle]] = (int(low, 16), int(high, 16))
    table_line = re.search(r"qcom,pdc_init_table = (.*);", node)[1]
    stock = re.findall(r'"([^"]*)"', table_line)
    assert len(ranges) == 7 and len(stock) == 4

    with tempfile.TemporaryDirectory() as directory:
        code, binary = Path(directory) / "power.c", Path(directory) / "power"
        code.write_text(PRELUDE + "\n".join(parts) + MAIN)
        subprocess.run(["clang", "-std=gnu17", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", str(code),
                        "-o", str(binary)], check=True)
        ours, sent, log = votes(binary, "haotian")
        assert "smpd1" not in ours and set(ours) == set(ranges) | {"ldof1", "ldog3"}, ours
        for rail, (low, high) in ranges.items():
            assert low <= ours[rail] * 1000 <= high, (rail, ours[rail], low, high)
        assert sent == stock and "took 4 of the 4" in log, sent
        k90, sent, log = votes(binary)
        assert k90 == {"ldof1": 880, "ldog3": 1200, "ldof3": 1800, "ldof2": 1200, "ldok6": 1800, "smpf5": 954,
                       "smpd4": 976, "smpd1": 976, "smpg3": 1866, "smpi7": 1316}, k90
        assert len(sent) == 21 and "took 21 of the 21" in log, sent
    print("PASS real supply votes and PDC messages: haotian's rails, ranges and table; the K90's unchanged")


if __name__ == "__main__":
    main()
