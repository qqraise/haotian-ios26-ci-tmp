#!/usr/bin/env python3
"""Compile the actual transformed gauge wait helpers; no MMIO/device access.
Usage: test_battery_wait.py <pinned-or-transformed-annibale_battery.c>
"""
from pathlib import Path
import subprocess
import sys
import tempfile
from apply_kernel import transform


def extract(text, signature):
    start = text.index(signature)
    pos = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[pos] == '{') - (text[pos] == '}')
        pos += 1
    return text[start:pos]


def main():
    original = Path(sys.argv[1]).read_text()
    source = original if 'static bool\nhaotian_battery_clock_high(void)' in original else transform(original)
    helpers = Path(__file__).with_name('haotian_battery_wait.inc').read_text()
    clock = extract(source, 'static bool\nclock_high(void)')
    # Ensure the long waits are only replaced on the read-only path.
    for milliseconds in ('100', 'SAMPLE_GAP_MS'):
        assert f'if (haotian_battery_readonly) {{ haotian_battery_sleep_ms({milliseconds}); }}' in source
        assert f'else {{ delay_for_interval({milliseconds}, NSEC_PER_MSEC); }}' in source
    assert extract(source, 'static void\npause_bus(void)') == extract(original, 'static void\npause_bus(void)')
    prelude = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#define NSEC_PER_USEC 1000u
#define NSEC_PER_MSEC 1000000u
#define SCL 1u
#define THREAD_UNINT 0
#define THREAD_CONTINUE_NULL nullptr
using event_t = void *;
static uint64_t now, busy, sleep_us, high_at, pending;
static unsigned blocks;
static bool bus_ok, haotian_battery_readonly, spurious_once, oversleep;
static uint64_t mach_absolute_time() { return now; }
static void clock_interval_to_deadline(uint32_t interval, uint32_t scale, uint64_t *out) {
    *out = now + uint64_t(interval) * scale / NSEC_PER_USEC;
}
static void delay_for_interval(uint32_t interval, uint32_t scale) {
    uint64_t elapsed = uint64_t(interval) * scale / NSEC_PER_USEC;
    now += elapsed; busy += elapsed;
}
static void pause_bus() { delay_for_interval(5, NSEC_PER_USEC); }
static void line(unsigned pin, bool high) { assert(pin == SCL && high); pause_bus(); }
static uint32_t rd(unsigned pin, unsigned offset) { assert(pin == SCL && offset == 4); return now >= high_at; }
static void assert_wait_deadline(event_t event, int, uint64_t deadline) { assert(event); pending = deadline; }
static void thread_block(void *) {
    assert(pending > now); ++blocks;
    uint64_t target = pending;
    if (spurious_once && pending - now > 1) { target = now + (pending - now) / 2; spurious_once = false; }
    if (oversleep) target += 100000;
    sleep_us += target - now; now = target;
}
static void reset(uint64_t ready) {
    now = busy = sleep_us = pending = blocks = 0; high_at = ready;
    bus_ok = true; haotian_battery_readonly = true; spurious_once = oversleep = false;
}
'''
    checks = r'''
int main() {
    reset(0); assert(clock_high() && busy == 5 && blocks == 0);
    reset(30); assert(clock_high() && now == 30 && blocks == 0);
    reset(40080); assert(clock_high() && now >= 40080 && now < 50005);
    assert(busy <= 55 && sleep_us > 39000 && blocks > 0);
    reset(UINT64_MAX); assert(!clock_high() && !bus_ok && now == 50005 && busy <= 55);
    reset(40080); spurious_once = true; assert(clock_high() && now >= 40080 && now < 50005);
    reset(UINT64_MAX); oversleep = true; assert(!clock_high() && !bus_ok && blocks == 1);
    // Sleep deadlines preserve minimum spacing across an early/spurious wake.
    reset(0); spurious_once = true; haotian_battery_sleep_ms(100);
    assert(now == 100000 && busy == 0 && blocks == 2);
    reset(0); haotian_battery_sleep_ms(250); assert(now == 250000 && busy == 0 && blocks == 1);
    // The original K90 path remains a 5 us polling loop without the new sleep helper.
    reset(UINT64_MAX); haotian_battery_readonly = false;
    assert(!clock_high() && !bus_ok && busy == 50005 && blocks == 0);
    puts("PASS gauge timing: immediate/short/stretched SCL, bounded timeout, spurious/late scheduler wake, 100/250 ms sleeps, original K90 branch and unchanged 5 us edges");
}
'''
    with tempfile.TemporaryDirectory() as directory:
        cpp = Path(directory) / 'wait.cpp'
        binary = Path(directory) / 'wait'
        cpp.write_text(prelude + helpers + '\n' + clock + '\n' + checks)
        subprocess.run(['clang++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=address,undefined', str(cpp), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
