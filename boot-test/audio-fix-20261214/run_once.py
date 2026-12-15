#!/usr/bin/env python3
"""One temporary boot, bounded capture, and Android recovery. Never flashes."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[1]
SERIAL = os.environ.get('HAOTIAN_ADB_SERIAL')
ap = argparse.ArgumentParser()
ap.add_argument('--serial', default=SERIAL, required=not SERIAL,
                help='Target device serial; alternatively set HAOTIAN_ADB_SERIAL')
ap.add_argument('--execute', action='store_true', required=True)
ap.add_argument('--from-bootloader', action='store_true', help='Resume a verified bootloader; no Android reboot')
ap.add_argument('--from-loader', action='store_true', help='Resume the identity-checked read-only DSU loader')
ap.add_argument('--inspect-audio-routes', action='store_true')
ap.add_argument('--run-name', default='device-run')
args = ap.parse_args()
SERIAL = args.serial
assert re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', SERIAL), 'invalid target serial'
assert not (args.from_bootloader and args.from_loader)
record = json.loads((ROOT / 'payload-manifest.json').read_text())
return_seconds = [int(t.split('=', 1)[1]) for t in record['cmdline'].split()
                  if t.startswith('loader_return_after=')]
assert len(return_seconds) == 1 and return_seconds[0] in (90, 150, 600)
payload = Path(record['payload'])
loader = WORK / 'boot-test/baseline/Mu-haotian-dsu-demand.img'
old_header = WORK / 'boot-test/display-stock-pixel/fb-stock-pixel/dsu-header.bin'
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(payload) == record['sha256']
assert sha(loader) == record['loader_sha256']
assert len(old_header.read_bytes()) == 4096
assert re.fullmatch(r'[a-z0-9-]+', args.run_name), 'invalid run directory name'
OUT = ROOT / (args.run_name + ('-loader' if args.from_loader else '-bootloader' if args.from_bootloader else ''))
OUT.mkdir(exist_ok=False)  # Refuse an accidental second experiment.
log = OUT / 'commands.jsonl'

def run(argv, timeout=12, required=True):
    began = time.monotonic()
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        rc, text = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired as error:
        rc, text = 124, str(error)
    entry = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'argv': list(map(str, argv)), 'returncode': rc, 'output': text,
             'seconds': time.monotonic() - began}
    with log.open('a') as stream:
        stream.write(json.dumps(entry) + '\n')
    if rc and required:
        raise RuntimeError(f'command failed: {argv}: {text}')
    return text

def fb(*words, serial='xnuloader', required=True, timeout=12):
    return run(['fastboot', '-s', serial, *map(str, words)], timeout, required)

def wait_fb(serial, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        devices = run(['fastboot', 'devices'])
        if any(line.split() and line.split()[0] == serial for line in devices.splitlines()):
            return
        time.sleep(1)
    raise RuntimeError(f'fastboot device {serial} not found')

def android(required=True):
    return run(['adb', '-s', SERIAL, 'shell',
                'getprop sys.boot_completed; getprop ro.product.device; '
                'getprop ro.boot.slot_suffix; cat /proc/sys/kernel/random/boot_id'],
               required=required)

full_captured = False
reported_audio_lines = set()
def snapshot(label):
    global full_captured
    fb('getvar', 'result', required=False)
    fb('oem', 'log')
    path = OUT / f'{label}.log'
    fb('get_staged', path)
    text = path.read_bytes().decode('utf-8', 'replace')
    hits = re.findall(r'kernel returned: log at (?:0x)?([0-9a-fA-F]+), (\d+) bytes', text)
    if hits and not full_captured:
        address, size = int(hits[-1][0], 16), int(hits[-1][1])
        assert 0x80000000 <= address < 0x1000000000 and 0 < size <= 32 * 1024 * 1024
        fb('oem', 'stage', f'{address:x}', f'{size:x}')
        full = OUT / 'kernel-full.log'
        fb('get_staged', full, timeout=30)
        assert full.stat().st_size == size, 'full log size mismatch'
        full_captured = True
        text += '\n' + full.read_bytes().decode('utf-8', 'replace')
    lines = [line for line in text.splitlines() if 'haudio:' in line or 'daudio:' in line or 'annibale-audio:' in line]
    fresh = [line for line in lines if line not in reported_audio_lines]
    reported_audio_lines.update(lines)
    if fresh:
        print('\n'.join(fresh[-8:]), flush=True)
    return bool(hits)

if not args.from_bootloader and not args.from_loader:
    before = android()
    assert before.splitlines()[:3] == ['1', 'haotian', '_b'], before
    (OUT / 'android-before.txt').write_text(before)
reboot_requested = False
failure = None
try:
    reboot_requested = True
    if not args.from_loader:
        if not args.from_bootloader:
            run(['adb', '-s', SERIAL, 'reboot', 'bootloader'])
        wait_fb(SERIAL, 120)
        assert 'product: haotian' in fb('getvar', 'product', serial=SERIAL)
        assert 'current-slot: b' in fb('getvar', 'current-slot', serial=SERIAL)
        fb('boot', loader, serial=SERIAL, timeout=25)
    wait_fb('xnuloader', 75)
    assert 'dsu-demand-01' in fb('getvar', 'version-bootloader')
    if not args.from_loader:
        fb('oem', 'dsu', 'demand', 'aefd51cae6dc43a4')
    fb('oem', 'dsu', 'read', '0', '1000')
    header = OUT / 'dsu-header.bin'
    fb('get_staged', header)
    assert header.read_bytes() == old_header.read_bytes(), 'DSU identity/header changed'
    if args.inspect_audio_routes:
        import sys
        subprocess.run([sys.executable, str(ROOT / 'read_audio_routes.py')], check=True, timeout=120)
    fb('stage', payload, timeout=30)
    fb('oem', 'run')
    began = time.monotonic()
    print('Audio bring-up candidate started; collecting HALO/TDM initialization and recovery logs.', flush=True)
    returned = False
    targets = (0, 5, 10, 20, 35, 50, 70, 90, 110)
    if return_seconds[0] == 150:
        targets += (130, 150, 170)
    if return_seconds[0] == 600:
        targets += (130, 150, 170, 240, 300, 420, 540, 610)
    for target in targets:
        remaining = target - (time.monotonic() - began)
        while remaining > 0:
            time.sleep(min(remaining, 30))
            remaining = target - (time.monotonic() - began)
        if snapshot(f'{target:03d}'):
            returned = True
            break
    if not returned:
        fb('oem', 'stop')
        time.sleep(2)
        snapshot('stopped')
    print(f'Capture complete; full_kernel_log={full_captured}', flush=True)
except Exception as error:
    failure = repr(error)
    (OUT / 'failure.txt').write_text(failure + '\n')
    print(f'Experiment error: {failure}', flush=True)
finally:
    if reboot_requested:
        devices = run(['fastboot', 'devices'], required=False)
        if 'xnuloader' in devices:
            # Stop first if capture failed while XNU was active.
            if failure:
                fb('oem', 'stop', required=False)
                try:
                    snapshot('error-final')
                except Exception:
                    pass
            fb('reboot', required=False)
        elif SERIAL in devices:
            fb('reboot', serial=SERIAL, required=False)
        deadline = time.monotonic() + 300
        recovered = False
        stock_rebooted = False
        last_fastboot_check = 0.0
        while time.monotonic() < deadline:
            after = android(required=False)
            if after.splitlines()[:3] == ['1', 'haotian', '_b']:
                (OUT / 'android-after.txt').write_text(after)
                recovered = True
                print('Android restored: haotian, slot B, boot completed.', flush=True)
                break
            if not stock_rebooted and time.monotonic() - last_fastboot_check >= 10:
                last_fastboot_check = time.monotonic()
                devices = run(['fastboot', 'devices'], required=False)
                if any(l.split() and l.split()[0] == SERIAL for l in devices.splitlines()):
                    product = fb('getvar', 'product', serial=SERIAL, required=False)
                    slot = fb('getvar', 'current-slot', serial=SERIAL, required=False)
                    if 'product: haotian' in product and 'current-slot: b' in slot:
                        fb('reboot', serial=SERIAL, required=False)
                        stock_rebooted = True
            time.sleep(3)
        (OUT / 'recovery.json').write_text(json.dumps({'android_restored': recovered,
            'experiment_error': failure, 'full_log_captured': full_captured}, indent=2) + '\n')
        if not recovered:
            raise RuntimeError('Android recovery not yet verified; inspect device state')
if failure:
    raise SystemExit(failure)
