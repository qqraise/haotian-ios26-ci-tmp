"""Compile and exercise the actual transformed DCS writer and worker on a host.

Usage: python3 test_lock.py path/to/MiniFramebufferDCS.inc
Hardware calls are stubbed; packet encoding and request handling use production code.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from apply_kernel import transform


def function(text, signature):
    start = text.index(signature)
    brace = text.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def main():
    source = Path(sys.argv[1]).read_text()
    if 'bool            want_valid;' not in source:
        source = transform(source)
    prelude = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>
#define DCS_PANEL_MIN 5u
#define DCS_PANEL_MAX 0x1a5eu
#define NSEC_PER_USEC 1000u
#define DCS_LOGGED_WRITES 16u
#define DCS_CHECKS 8u
#define DCS_SETTLE_MS 300u
#define kMillisecondScale 1
enum { DCS_OFF, DCS_START, DCS_READY, DCS_FAILED };
using thread_call_param_t = void *;
struct { int state; bool want_valid, canRead; uint32_t want, sent, writes, checks;
uint64_t sentAt, period; void *lock, *call, *check; } dcs;
struct dcs_regs { uint32_t status=0, fifo=0, timeout=0, ints=0, ack=0; };
static uint64_t now = 1000000000;
static uint32_t annibale_bl_trace;
static std::vector<uint32_t> packets;
static bool fail_packet;
static unsigned deferred;
static void dcs_snap(dcs_regs *) {}
static uint64_t mach_absolute_time() { return now; }
static void absolutetime_to_nanoseconds(uint64_t v, uint64_t *out) { *out = v; }
static const char *dcs_send(const uint32_t *w, unsigned n, uint32_t length) {
    assert(n == 2 && length == 8 && w[0] == 0xc0390003u);
    if (fail_packet) return "injected transport failure";
    packets.push_back(((w[1] >> 8) & 255) * 256 + ((w[1] >> 16) & 255));
    return nullptr;
}
static const char *dcs_problem(const dcs_regs *, const dcs_regs *) { return nullptr; }
static void dcs_fail(const char *) { dcs.state = DCS_FAILED; }
static void IOLog(const char *, ...) {}
static void annibale_tl(const char *, ...) {}
static uint64_t micros(uint64_t v) { return v / 1000; }
static void IOLockLock(void *) {}
static void IOLockUnlock(void *) {}
static void dcs_test() { dcs.state = DCS_READY; dcs.sent = 900; }
static void thread_call_enter_delayed(void *, uint64_t) { ++deferred; }
static void clock_interval_to_deadline(unsigned, unsigned, uint64_t *out) { *out = now + 300000000; }
static uint32_t gDcs = 4;
'''
    checks = r'''
int main() {
    dcs.state = DCS_READY; dcs.sent = 900; dcs.period = 8333000;
    // No API request at boot: keep inherited brightness.
    dcs_run(nullptr, nullptr); assert(packets.empty());
    assert(MiniIOMobileFramebufferDCS(0));
    dcs_run(nullptr, nullptr); assert(packets.back() == 0 && dcs.sent == 0);
    auto count = packets.size(); dcs_run(nullptr, nullptr); assert(packets.size() == count);
    // Wake restores brightness; pacing defers until next refresh.
    assert(MiniIOMobileFramebufferDCS(900));
    dcs_run(nullptr, nullptr); assert(packets.size() == count && deferred);
    now += dcs.period; dcs_run(nullptr, nullptr); assert(packets.back() == 900);
    now += dcs.period; assert(MiniIOMobileFramebufferDCS(1));
    dcs_run(nullptr, nullptr); assert(packets.back() == DCS_PANEL_MIN);
    now += dcs.period; assert(MiniIOMobileFramebufferDCS(0xffffffff));
    dcs_run(nullptr, nullptr); assert(packets.back() == DCS_PANEL_MAX);
    // Off requested during initialization survives the startup brightness write.
    dcs = {}; dcs.state = DCS_START; dcs.period = 8333000;
    assert(MiniIOMobileFramebufferDCS(0)); dcs_run(nullptr, nullptr); assert(packets.back() == 0);
    // A failed packet must keep the previous sent value and stop DCS writes.
    now += dcs.period; fail_packet = true; assert(MiniIOMobileFramebufferDCS(800));
    dcs_run(nullptr, nullptr); assert(dcs.state == DCS_FAILED && dcs.sent == 0);
    assert(!MiniIOMobileFramebufferDCS(0));
    gDcs = 3; dcs.state = DCS_READY; assert(!MiniIOMobileFramebufferDCS(0));
    puts("PASS: startup, off, duplicate, wake, pacing, clamps, startup-off, transport failure, disabled DCS");
}
'''
    code = prelude + '\n' + '\n'.join(function(source, sig) for sig in (
        'static bool\ndcs_write(uint32_t value, bool log)',
        'static void\ndcs_run(thread_call_param_t, thread_call_param_t)',
        'bool\nMiniIOMobileFramebufferDCS(uint32_t value)')) + '\n' + checks
    with tempfile.TemporaryDirectory() as directory:
        cpp = Path(directory) / 'test.cpp'
        binary = Path(directory) / 'test'
        cpp.write_text(code)
        subprocess.run(['clang++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', str(cpp), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
