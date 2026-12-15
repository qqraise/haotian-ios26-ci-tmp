#!/usr/bin/env python3
"""Exercise PID 1 and prepared/stock launchd handoff without making any syscall."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parent
source = (root / 'audio_hal_mount.c').read_text()
body = source[source.index('__attribute__((used, noreturn))'):source.index('__attribute__((naked, used))')]
harness = r'''
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
typedef unsigned long word;
static jmp_buf finish;
static const char *mode;
static unsigned mounts, ios_execs, stock_execs;
static word call4(word number, word a, word b, word c, word d) {
    if (number == 20) return strcmp(mode, "not-pid1") ? 1 : 2;
    if (number == 167) {
        assert(!strcmp((const char *)a,"bindfs"));
        assert(!strcmp((const char *)b,"/System/Library/Audio/Plug-Ins/HAL"));
        assert(c == 1 && !strcmp((const char *)d,"/annibale/hal"));
        mounts++;
        return !strcmp(mode,"mount-failed") ? (word)-1 : 0;
    }
    if (number == 4) { assert(a == 1 && b && c); return c; }
    if (number == 1) { assert(a == 1); longjmp(finish,1); }
    assert(number == 59 && d == 0);
    const char *path = (const char *)a;
    const char *const *args = (const char *const *)b;
    const char *const *env = (const char *const *)c;
    assert(!strcmp(args[0],path) && args[1] == NULL);
    assert(!strcmp(env[0],"PATH=/var/jb/usr/bin:/var/jb/bin:/var/jb/usr/sbin:/var/jb/sbin:/bin:/sbin:/usr/bin:/usr/sbin"));
    assert(!strcmp(env[1],"HOME=/var/mobile") && !strcmp(env[2],"TERM=dumb") && env[3] == NULL);
    if (!strcmp(path,"/sbin/launchd.ios")) {
        ios_execs++;
        if (!strcmp(mode,"flash")) return (word)-2;
        if (!strcmp(mode,"permission")) return (word)-13;
    } else {
        assert(!strcmp(mode,"flash") && !strcmp(path,"/sbin/launchd"));
        stock_execs++;
    }
    longjmp(finish,2);
}
/* PRODUCTION */
int main(int argc,char **argv) {
    assert(argc == 2); mode = argv[1];
    int result = setjmp(finish);
    if (result == 0) audio_mount_main();
    assert(mounts == (strcmp(mode,"not-pid1") != 0));
    assert(ios_execs == (strcmp(mode,"not-pid1") != 0));
    assert(stock_execs == (strcmp(mode,"flash") == 0));
    assert(result == ((!strcmp(mode,"not-pid1") || !strcmp(mode,"permission")) ? 1 : 2));
    printf("PASS audio PID 1 handoff: %s\n",mode);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='haotian-audio-handoff-') as tmp:
    c, binary = Path(tmp) / 'test.c', Path(tmp) / 'test'
    c.write_text(harness.replace('/* PRODUCTION */', body))
    subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    str(c), '-o', str(binary)], check=True)
    for mode in ('prepared', 'flash', 'permission', 'mount-failed', 'not-pid1'):
        subprocess.run([str(binary), mode], check=True)
