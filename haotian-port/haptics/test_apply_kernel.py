#!/usr/bin/env python3
"""Run the real annibale_haptic_init() for both boards: does its thread, which writes the PMIC, start?

usage: test_apply_kernel.py <kernel-tree>
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from apply_kernel import haptic

HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef int kern_return_t; typedef void *thread_t; typedef int wait_result_t;
#define KERN_SUCCESS 0
#define VMAX_MV 1300
#define CUSTOM_VMAX_MV 8300
#define VMAX_STEP_MV 50
static int level; static uint32_t amplitude = 0x60, vmax_ios_mv = 3600; static unsigned started;
static int args; static char **arg;
static bool annibale_platform_is_annibale(void) { return true; }
static int PE_parse_boot_argn(const char *name, void *out, unsigned size)
{
	size_t n = strlen(name);
	assert(size == 4);
	for (int i = 1; i < args; i++) {
		if (strncmp(arg[i], name, n) == 0 && arg[i][n] == '=') { int v = atoi(arg[i] + n + 1); memcpy(out, &v, 4); return 1; }
	}
	return 0;
}
static void haptic_thread(void *p, wait_result_t r) { (void)p; (void)r; }
static int kernel_thread_start(void (*f)(void *, wait_result_t), void *p, thread_t *t) { assert(f == haptic_thread); (void)p; *t = 0; started++; return 0; }
static void thread_deallocate(thread_t t) { (void)t; }
'''


def main():
    text = haptic((Path(sys.argv[1]) / "xnu/files/bsd/dev/annibale/annibale_haptic.c").read_text(encoding="utf-8"))
    assert text == haptic(text)
    start = text.index("void\nannibale_haptic_init(void)")
    body = text[start:text.index("\n}\n", start) + 3]
    with tempfile.TemporaryDirectory() as directory:
        source, binary = Path(directory) / "t.c", Path(directory) / "t"
        source.write_text(HARNESS + body + "int main(int c, char **v) { args = c; arg = v; annibale_haptic_init(); "
                          "fprintf(stderr, \"%u %d\\n\", started, started ? level : 0); return 0; }\n")
        subprocess.run(["clang", "-std=gnu17", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", str(source),
                        "-o", str(binary)], check=True)
        for arguments, expected in ((["fb_haotian=1"], "0 0"), (["fb_haotian=1", "hv_haptic=4"], "0 0"),
                                    (["fb_haotian=1", "hv_haptic=2"], "0 0"), (["fb_haotian=1", "hv_haptic=1"], "1 1"),
                                    (["fb_haotian=1", "hv_haptic=0"], "0 0"), ([], "1 4"), (["hv_haptic=3"], "1 3"),
                                    (["hv_haptic=0"], "0 0"), (["fb_haotian=0"], "1 4")):
            result = subprocess.run([str(binary), *arguments], check=True, capture_output=True, text=True)
            assert result.stderr.strip() == expected, (arguments, result.stderr)
    print("PASS real annibale_haptic_init: the PMIC's haptics block stays off on haotian, the K90's default unchanged")


if __name__ == "__main__":
    main()
