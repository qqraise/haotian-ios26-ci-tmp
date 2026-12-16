#!/usr/bin/env python3
"""Run the actual amplifier state machine with only OS/I2C boundaries mocked."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
play = (root / 'haotian_cs35l43_play.inc').read_text()
slot = '''static const volatile uint8_t haotian_fw_slot[HH_CAPACITY]
    __attribute__((used,section("__DATA,__cs35fw"))) = "HCS35SLOTv1";'''
assert play.count(slot) == 1
play = play.replace(slot, 'static uint8_t haotian_fw_slot[HH_CAPACITY];')
play = play.replace('#include <kern/kalloc.h>', '')
host = (root / 'test_play_host.c').read_text()
assert host.count('/* PRODUCTION_PLAY */') == 1
with tempfile.TemporaryDirectory(prefix='haotian-play-test-') as tmp:
    source, binary = Path(tmp) / 'play.c', Path(tmp) / 'play'
    source.write_text(host.replace('/* PRODUCTION_PLAY */', play))
    subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I', str(root), str(source), '-o', str(binary)], check=True)
    for mode in ('normal', 'normal-verify', 'bad-bundle', 'load-failure', 'program-corruption', 'preflight-mpu', 'second-amp-failure',
                 'thermal-fault', 'mute-bus-failure', 'mailbox-error', 'mailbox-wrap', 'heartbeat-stall',
                 'diagnostic-window', 'diagnostic-off'):
        subprocess.run([str(binary), str(Path(sys.argv[1]).resolve()), mode], check=True)
