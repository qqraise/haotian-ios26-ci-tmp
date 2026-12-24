#!/usr/bin/env python3
"""Run the real exception_handler() and check which platforms keep a firmware fault for the host.

On an SM8750 phone a UEFI exception on the watching core while XNU runs must be recorded and served
over USB before the PSCI reset. Without that the phone resets at once with no panic text anywhere.
"""
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def cut(text, begin, end):
    start = text.index(begin)
    return text[start:text.index(end, start)]


def main():
    fault = (HERE / 'loader_04_fault_payload_nvram.inc').read_text()
    survey = (HERE / 'loader_02_platform_cpu_ufs_survey.inc').read_text()
    usb_entry = (HERE / 'loader_06_usb_entry.inc').read_text()
    assert 'if (platform_is_sm8750() || kernel_resources_held || firmware_fault) {\n\t\t\t\t/* SM8750 phones' in usb_entry
    handler = cut(fault, 'static void EFIAPI\nexception_handler(', '/* LC-EXC-END */')
    # Host stand-ins: the mask instruction becomes a no-op, the final halt leaves the handler.
    assert handler.count('__asm__ volatile ("msr daifset, #0xf");\n\tfor (;;) {\n\t}') == 1
    handler = handler.replace('__asm__ volatile ("msr daifset, #0xf");\n\tfor (;;) {\n\t}', 'longjmp(halted, 1);')
    reboot_fn = cut(survey, 'static void\nreboot(void)', '/*\n * Return-from-kernel support.')
    assert reboot_fn.count('__asm__ volatile ("msr daifset, #0xf");\n\t\tfor (;;) {\n\t\t}') == 1
    reboot_fn = reboot_fn.replace('__asm__ volatile ("msr daifset, #0xf");\n\t\tfor (;;) {\n\t\t}', 'longjmp(halted, 1);')
    assert reboot_fn.count('ST->rt->reset_system(0 /* EfiResetCold */, 0, 0, NULL);\n\tfor (;;) {\n\t}') == 1
    reboot_fn = reboot_fn.replace('ST->rt->reset_system(0 /* EfiResetCold */, 0, 0, NULL);\n\tfor (;;) {\n\t}',
                                  'ST->rt->reset_system(0 /* EfiResetCold */, 0, 0, NULL);\n\tlongjmp(halted, 1);')
    family = cut(survey, 'static int\nplatform_is_sm8750(void)', '/* ----')
    code = r'''
#include <assert.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define EFIAPI
#define FAULT_SERVE_SECONDS 300
enum { EXC_CTX_ELR, EXC_CTX_ESR, EXC_CTX_FAR, EXC_CTX_LR, EXC_CTX_SP, EXC_CTX_SPSR };
struct platform { const char *name; };
static const struct platform platform_annibale = {"annibale"}, platform_haotian = {"haotian"}, platform_qemu = {"qemu"};
static const struct platform *PLAT;
static jmp_buf halted;
static char __ImageBase;
static int active_watch, kernel_resources_held, firmware_fault, screen_quiet;
static const void *running_live;
static uint64_t counter, frequency;
static unsigned polls, composed, psci, uefi_resets, flushed, takebacks;
static char result[64];
#define READ_SYSREG(reg) (strcmp(#reg, "CNTFRQ_EL0") == 0 ? frequency : (counter += 10))
static void print(const char *f, ...) { (void)f; }
static void held_irq_mask(void) {}
static void hc_take_back(const char *w) { (void)w; takebacks++; }
static void set_result(const char *w, uint64_t a, uint64_t b) { (void)a; (void)b; if (strcmp(w, "reset-failed")) strcpy(result, w); }
static void compose_logs(const char *k, uint64_t n) { (void)k; (void)n; assert(!psci); composed++; }
static void usb_poll_command(void) { assert(composed && firmware_fault && !psci); polls++; }
static int64_t psci_reset_attempt(void) { psci++; return -1; }
static void flush_log(void) { flushed++; }
static void reset_system(int t, int s, int n, void *d) { (void)t; (void)s; (void)n; (void)d; uefi_resets++; }
static struct { void (*reset_system)(int, int, int, void *); } runtime = {reset_system};
static struct { __typeof__(&runtime) rt; } table = {&runtime}, *ST = &table;
''' + family + handler + reboot_fn + r'''
static void run(const struct platform *p, int held, uint64_t freq) {
    uint64_t ctx[8] = {0};
    PLAT = p; kernel_resources_held = held; frequency = freq; screen_quiet = 1; active_watch = 1;
    firmware_fault = 0; counter = 0; running_live = &table; result[0] = 0;
    polls = composed = psci = uefi_resets = flushed = takebacks = 0;
    if (!setjmp(halted)) exception_handler(0, ctx);
    assert(!active_watch);
}
static void run_reboot(const struct platform *p, int held, int faulted) {
    PLAT = p; kernel_resources_held = held; firmware_fault = faulted;
    polls = composed = psci = uefi_resets = flushed = takebacks = 0;
    if (!setjmp(halted)) reboot();
}
int main(void) {
    const struct platform *phones[] = {&platform_annibale, &platform_haotian};
    for (unsigned i = 0; i < 2; i++) for (int held = 0; held <= 1; held++) {
        run(phones[i], held, 100);
        assert(!strcmp(result, "firmware-fault") && composed == 1 && polls > 1000 && polls <= 3001);
        assert(psci == 1 && !uefi_resets && !flushed && !running_live);
        run(phones[i], held, 0);             /* no counter: recorded, not served, still reset */
        assert(!strcmp(result, "firmware-fault") && composed == 1 && polls == 0 && psci == 1);
    }
    run(&platform_qemu, 0, 100);
    assert(!result[0] && !polls && !psci && uefi_resets == 1 && flushed == 1);
    run(&platform_qemu, 1, 100);
    assert(!polls && psci == 1 && !uefi_resets && !flushed);
    for (unsigned i = 0; i < 2; i++) {
        run_reboot(phones[i], 0, 0);
        assert(psci == 1 && !uefi_resets && !takebacks && !flushed);
    }
    run_reboot(&platform_qemu, 0, 0);
    assert(!psci && uefi_resets == 1 && takebacks == 1 && flushed == 1);
    run_reboot(&platform_qemu, 1, 0);
    assert(psci == 1 && !uefi_resets && !takebacks && !flushed);
    puts("PASS firmware fault state and SM8750 PSCI reboot: annibale and haotian record/serve faults and take direct PSCI reboot, other platforms unchanged");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as directory:
        source, binary = Path(directory) / 'fault.c', Path(directory) / 'fault'
        source.write_text(code)
        subprocess.run(['clang', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                        str(source), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
