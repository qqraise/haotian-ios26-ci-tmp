"""Check the fb_haotian brightness range on a host, using the lines the patch actually writes.

usage: python3 test_safety.py <kernel-tree>

The tree must already have display-lock applied (kernel.yml runs it before this). The two files are copied
to a temporary tree, apply_kernel.py is run on the copy, and the macros and clamp expressions are pulled
back out of the result. They are compiled with clang++ -Werror and ASan/UBSan for fb_haotian=0 and =1.
A copy with the upper bound put back to 0x1a5e must fail for fb_haotian=1.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from apply_kernel import BL_REL, DCS_REL, apply_tree

HARNESS = r'''
#include <cstdint>
#include <cstdio>
#define TUNABLE(type, name, boot, def) type name = (FB_HAOTIAN_BOOT)
#define FB_HAOTIAN_EXPECT (FB_HAOTIAN_BOOT == 1)
@DCS_LINES@
@BL_LINES@
static uint32_t dcs_clamp(uint32_t value) { return @DCS_RHS@; }
static uint32_t bl_clamp(uint32_t v) { return @BL_RHS@; }
static int failures = 0;
#define CHECK(x) do { if (!(x)) { std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #x); failures++; } } while (0)
int main() {
    const uint32_t lo = FB_HAOTIAN_EXPECT ? 0x0fu : 5u;
    const uint32_t hi = FB_HAOTIAN_EXPECT ? 0x1554u : 0x1a5eu;
    CHECK(dcs_clamp(0) == 0);
    CHECK(dcs_clamp(1) == lo);
    CHECK(dcs_clamp(lo) == lo);
    CHECK(dcs_clamp(hi) == hi);
    CHECK(dcs_clamp(hi + 1) == hi);
    CHECK(dcs_clamp(0x1fff) == hi);
    CHECK(bl_clamp(0) == lo);
    CHECK(bl_clamp(1) == lo);
    CHECK(bl_clamp(hi) == hi);
    CHECK(bl_clamp(hi + 1) == hi);
    CHECK(bl_clamp(0x1fff) == hi);
    std::printf("fb_haotian=%d lo=%#x hi=%#x failures=%d\n", FB_HAOTIAN_BOOT, lo, hi, failures);
    return failures != 0;
}
'''


def pick(text, pattern):
    found = re.findall(pattern, text, re.M)
    if len(found) != 1:
        raise ValueError(f'expected one line matching {pattern!r}, found {len(found)}')
    return found[0]


def extract(dcs_text, bl_text):
    dcs_tunable = pick(dcs_text, r'^static TUNABLE\(uint32_t, gDCSHaotianRange.*$')
    bl_tunable = pick(bl_text, r'^static TUNABLE\(uint32_t, gBLHaotianRange.*$')
    dcs_min = pick(dcs_text, r'^#define DCS_PANEL_MIN .*$')
    dcs_max = pick(dcs_text, r'^#define DCS_PANEL_MAX .*$')
    bl_min = pick(bl_text, r'^#define kBLValueMin .*$')
    bl_max = pick(bl_text, r'^#define kBLValueMax .*$')
    dcs_rhs = pick(dcs_text, r'^\tvalue = (value == 0 \? 0 : .*);$')
    bl_rhs = pick(bl_text, r'^\s*v = (v < kBLValueMin .*);$')
    dcs_lines = '\n'.join([dcs_tunable.rstrip(';') + ';', dcs_min, dcs_max])
    bl_lines = '\n'.join([bl_tunable.rstrip(';') + ';', bl_min, bl_max])
    return dcs_lines, bl_lines, dcs_rhs, bl_rhs


def build_and_run(workdir, lines, boot):
    dcs_lines, bl_lines, dcs_rhs, bl_rhs = lines
    source = HARNESS.replace('@DCS_LINES@', dcs_lines).replace('@BL_LINES@', bl_lines)
    source = source.replace('@DCS_RHS@', dcs_rhs).replace('@BL_RHS@', bl_rhs)
    cpp = workdir / f'harness-{boot}.cpp'
    exe = workdir / f'harness-{boot}'
    cpp.write_text(source)
    build = subprocess.run(
        ['clang++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
         f'-DFB_HAOTIAN_BOOT={boot}', str(cpp), '-o', str(exe)],
        capture_output=True, text=True)
    if build.returncode != 0:
        print(build.stdout + build.stderr)
        return 2
    run = subprocess.run([str(exe)], capture_output=True, text=True)
    print((run.stdout + run.stderr).rstrip())
    return run.returncode


def main():
    root = Path(sys.argv[1]).resolve()
    dcs_src = (root / 'xnu/files' / DCS_REL).read_text(encoding='utf-8')
    bl_src = (root / 'xnu/files' / BL_REL).read_text(encoding='utf-8')
    if 'value == 0 ? 0 :' not in dcs_src:
        sys.exit('display-lock must be applied before display-safety (its zero-request clamp is missing)')

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6'):
            for rel, text in ((DCS_REL, dcs_src), (BL_REL, bl_src)):
                path = tmp / tree / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')

        apply_tree(tmp)
        first = (tmp / 'xnu/files' / DCS_REL).read_text(encoding='utf-8'), \
                (tmp / 'xnu/files' / BL_REL).read_text(encoding='utf-8')
        apply_tree(tmp)
        second = (tmp / 'xnu/files' / DCS_REL).read_text(encoding='utf-8'), \
                 (tmp / 'xnu/files' / BL_REL).read_text(encoding='utf-8')
        if first != second:
            sys.exit('apply_kernel.py is not idempotent')

        dcs_text, bl_text = second
        if 'saved_v < 5' in dcs_text or 'saved_v < DCS_PANEL_MIN' not in dcs_text:
            sys.exit('startup brightness floor is not tied to DCS_PANEL_MIN')
        lines = extract(dcs_text, bl_text)
        work = tmp / 'check'
        work.mkdir()
        for boot in (0, 1):
            if build_and_run(work, lines, boot) != 0:
                sys.exit(f'fb_haotian={boot} range check failed')

        upper_put_back = tuple(
            text.replace('0x1554u', '0x1a5eu') if i in (0, 1) else text
            for i, text in enumerate(lines))
        if build_and_run(work, upper_put_back, 1) == 0:
            sys.exit('restoring the 0x1a5e ceiling for fb_haotian=1 was not caught')
        print('mutation caught: ceiling 0x1a5e for fb_haotian=1 fails')

        broken_root = tmp / 'broken'
        for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6'):
            for rel in (DCS_REL, BL_REL):
                path = broken_root / tree / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('/* anchors missing */\n', encoding='utf-8')
        try:
            apply_tree(broken_root)
        except (ValueError, FileNotFoundError):
            print('missing anchors are rejected')
        else:
            sys.exit('apply_kernel.py accepted a tree without its anchors')

    print('display-safety host checks passed')


if __name__ == '__main__':
    main()
