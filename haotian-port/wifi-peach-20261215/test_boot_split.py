#!/usr/bin/env python3
"""Compile the transformed BHIe setup and real MHI state machine; no device access."""
from pathlib import Path
import subprocess
import sys
import tempfile

from apply_kernel import firmware


def main(root):
    mhi = Path(root) / "xnu/files/bsd/dev/mhi"
    source = (mhi / "mhi_pcie_fw.c").read_text()
    fixed = firmware(source)
    assert firmware(fixed) == fixed
    start = fixed.index("\t/* PEACH_BHIE_PAYLOAD:")
    end = fixed.index("\t__builtin_arm_dsb", start)
    block = fixed[start:end]
    # Exercise the actual BHI request as well as the generated vector setup.
    prelude = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "mhi_boot.h"
#define SEGMENT (512u << 10)
static uint32_t device, entries;
static uint32_t mhi_pcie_radio_device(void) { return device; }
static bool vectors(MhiBhieEntry *table, const uint64_t *seg_pa, uint32_t size) {
'''
    tests = r'''
    return true;
}
static uint32_t regs[1024];
static uint32_t read_reg(void *c, uint32_t r) { (void)c; return regs[r / 4]; }
static void write_reg(void *c, uint32_t r, uint32_t v) { (void)c; regs[r / 4] = v; }
static void check(uint32_t id, uint32_t size) {
    uint64_t addresses[32];
    MhiBhieEntry table[256] = {0};
    for (unsigned i = 0; i < 32; ++i) addresses[i] = 0x10000000u + i * 0x100000u;
    device = id;
    bool valid = vectors(table, addresses, size);
    if (id == 0x110e && size <= SEGMENT) { assert(!valid); return; }
    assert(valid);
    unsigned first = id == 0x110e ? 1 : 0;
    uint32_t remaining = size - first * SEGMENT, total = 0;
    assert(entries == (remaining + SEGMENT - 1) / SEGMENT);
    for (unsigned i = 0; i < entries; ++i) {
        assert(table[i].address == addresses[i + first]);
        assert(table[i].size == (remaining > SEGMENT ? SEGMENT : remaining));
        remaining -= (uint32_t)table[i].size;
        total += (uint32_t)table[i].size;
    }
    assert(total == size - first * SEGMENT && remaining == 0);
    assert(table[entries].size == 0);

    memset(regs, 0, sizeof(regs));
    regs[MHI_BHIOFF / 4] = 0x100;
    regs[MHI_BHIEOFF / 4] = 0x224;
    MhiIo io = {read_reg, write_reg, NULL, sizeof(regs)};
    MhiBoot boot;
    assert(mhi_boot_open(&boot, &io) == 0);
    assert(mhi_boot_begin(&boot, 0, addresses[0], size < SEGMENT ? size : SEGMENT,
                         0x20000000, entries * sizeof(*table), 0x5eed) == MhiSblLoading);
    assert(regs[(boot.bhi + MHI_BHI_IMGADDR_LOW) / 4] == addresses[0]);
    assert(regs[(boot.bhi + MHI_BHI_IMGSIZE) / 4] == (size < SEGMENT ? size : SEGMENT));
    regs[(boot.bhi + MHI_BHI_STATUS) / 4] = 0x80005eed;
    regs[(boot.bhi + MHI_BHI_EXECENV) / 4] = MhiEeSbl;
    regs[MHI_STATUS / 4] = MHI_STATUS_READY;
    assert(mhi_boot_step(&boot) == MhiNeedContexts);
    assert(mhi_boot_contexts_done(&boot) == MhiImageLoading);
    assert(regs[(boot.bhie + MHI_BHIE_TXVECSIZE) / 4] == entries * sizeof(*table));
    regs[(boot.bhie + MHI_BHIE_TXVECSTATUS) / 4] = 0x80005eee;
    assert(mhi_boot_step(&boot) == MhiWaitMission);
    // Transfer success alone must not become mission-mode success.
    assert(mhi_boot_step(&boot) == MhiWaitMission);
    regs[(boot.bhi + MHI_BHI_EXECENV) / 4] = MhiEeAmss;
    assert(mhi_boot_step(&boot) == MhiDone);
}
int main(void) {
    const uint32_t sizes[] = {1, SEGMENT - 1, SEGMENT, SEGMENT + 1, 2 * SEGMENT,
                             6930496, 7000128, 32 * SEGMENT};
    for (unsigned i = 0; i < sizeof(sizes) / sizeof(*sizes); ++i) {
        check(0x110e, sizes[i]);
        check(0x1107, sizes[i]);
    }
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        test = path / "split.c"
        test.write_text(prelude + block + tests)
        binary = path / "split"
        subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-fsanitize=address,undefined", "-I", str(mhi), str(test),
                        str(mhi / "mhi_boot.c"), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True, stdout=subprocess.DEVNULL)
        # A regression back to whole-file BHIe must fail the same executable assertions.
        mutant = (prelude + block + tests).replace(
            "mhi_pcie_radio_device() == 0x110e ? 1u : 0u", "mhi_pcie_radio_device() == 0x110e ? 0u : 0u")
        test.write_text(mutant)
        subprocess.run(["clang", "-std=c11", "-I", str(mhi), str(test),
                        str(mhi / "mhi_boot.c"), "-o", str(binary)], check=True)
        result = subprocess.run([str(binary)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert result.returncode != 0, "whole-image BHIe regression was not detected"
    print("PASS: PEACH payload split, K90 unchanged, boundaries, real BHI/BHIe state machine, regression rejected")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_boot_split.py <pinned-kernel-tree>")
    main(sys.argv[1])
