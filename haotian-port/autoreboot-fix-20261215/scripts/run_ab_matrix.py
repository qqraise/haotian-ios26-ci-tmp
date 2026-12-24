#!/usr/bin/env python3
"""Run the 120 Hz / battery A/B matrix on the phone and read the panic text back afterwards.

For each variant this script:
  1. calls boot_autolock_monitor.py with the matching payload and the diagnostic loader image,
     which does a temporary `fastboot boot` (no flashing, Android slot B is untouched);
  2. waits for Android to come back (the reboot path always lands on slot B);
  3. calls paniclog/read_part.py to read the first 256 KiB of `rawdump`, where the
     diagnostic kernel persisted the panic text at offset 0;
  4. extracts the printable panic text and writes a per-variant report.

Usage:
    python3 run_ab_matrix.py                      # the three 120 Hz / battery variants
    python3 run_ab_matrix.py --image IMG --variants gauge-only gauge-loader loader-only none
                                                  # kernel gauge x loader EFI battery service
    python3 run_ab_matrix.py --variants ab-both  # one variant
    python3 run_ab_matrix.py --seconds 420

Requires: phone on adb, HAOTIAN_SERIAL set to its serial, diagnostic image .tmp/paniclog/Mu-haotian-dsu-diag.img,
three payloads in .tmp/autolock/ from build_ab_variants.py.
"""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(os.environ.get('HAOTIAN_ROOT') or pathlib.Path(__file__).resolve().parents[3])
WORK = pathlib.Path(os.environ.get('HAOTIAN_WORK') or ROOT / '.tmp')
ADB = os.environ.get('ADB') or shutil.which('adb') or 'adb'
HERE = pathlib.Path(__file__).resolve().parent
MONITOR = HERE / 'boot_autolock_monitor.py'
READ_PART = ROOT / 'haotian-port/paniclog/read_part.py'
PAYLOADS = WORK / 'autolock'
DIAG = WORK / 'paniclog/Mu-haotian-dsu-diag.img'
MANIFEST = PAYLOADS / 'ab-variants.json'
DEFAULT = ['ab-both', 'ab-nomanual', 'ab-nobatt']
LOADER_MATRIX = ['gauge-only', 'gauge-loader', 'loader-only', 'none']   # need a loader that knows loader_battery=
ALL = DEFAULT + LOADER_MATRIX

ap = argparse.ArgumentParser()
ap.add_argument('--variants', nargs='+', default=DEFAULT, choices=ALL)
ap.add_argument('--seconds', type=int, default=420)
ap.add_argument('--step', type=float, default=1.0)
ap.add_argument('--out', type=pathlib.Path, default=None)
ap.add_argument('--image', type=pathlib.Path, default=DIAG, help='loader boot image')
ap.add_argument('--skip-read', action='store_true', help='do not read rawdump (loader already re-read)')
ap.add_argument('--fingerprint', default=None, help='16-hex-char DSU lp_metadata fingerprint forwarded to monitor')
ap.add_argument('--android-slot', default='auto', choices=('auto', '_a', '_b'),
                help='expected Android slot suffix forwarded to monitor')
a = ap.parse_args()
SERIAL = os.environ.get('HAOTIAN_SERIAL') or sys.exit('set HAOTIAN_SERIAL to the phone serial shown by `adb devices`')
if set(a.variants) & set(LOADER_MATRIX) and a.image == DIAG:
    sys.exit('the loader_battery variants need --image with a dsu-batt-ab-02 loader: older loaders ignore the argument')

OUT = a.out or (PAYLOADS / time.strftime('abmatrix-%Y%m%d-%H%M%S'))
OUT.mkdir(parents=True, exist_ok=False)

manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
report = {'out': str(OUT), 'started_wall': time.time(), 'image': str(a.image), 'variants': {}}
(OUT / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')


def save():
    (OUT / 'summary.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')


def printable(data):
    """Extract the panic text from the rawdump diagnostic area."""
    # The panic writer stores a NUL/whitespace padded text blob at offset 0.
    text = data.split(b'\0')[0].decode('utf-8', 'replace')
    return text


for name in a.variants:
    payload = PAYLOADS / f'run-payload-{name}.bin'
    vdir = OUT / name
    vdir.mkdir(exist_ok=True)
    if not payload.exists():
        print('missing payload', payload, flush=True)
        continue
    expected = manifest.get('variants', {}).get(name, {}).get('sha256')
    print(f'=== {name} ===', flush=True)
    entry = {'payload': str(payload), 'expected_sha256': expected}
    report['variants'][name] = entry
    save()

    cmd = [sys.executable, str(MONITOR), '--payload', str(payload), '--image', str(a.image),
           '--seconds', str(a.seconds), '--step', str(a.step), '--android-slot', a.android_slot,
           '--out', str(vdir / 'monitor')]
    if a.fingerprint:
        cmd += ['--fingerprint', a.fingerprint]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    (vdir / 'monitor.stdout.log').write_text((p.stdout or '') + '\n=== STDERR ===\n' + (p.stderr or ''))
    entry['monitor_rc'] = p.returncode
    entry['monitor_seconds'] = round(time.time() - t, 1)
    state = vdir / 'monitor/state.json'
    if state.exists():
        st = json.loads(state.read_text())
        entry['survived_seconds'] = st.get('survived_seconds')
        entry['result_after_stop'] = st.get('result_after_stop')
        entry['android_restored'] = st.get('android_restored')
        entry['android_boot_reason_head'] = st.get('android_boot_reason_head')
        entry['after'] = len(st.get('after') or [])
        entry['failure'] = st.get('failure')
        # A fault kept by the loader is the evidence that a silent PSCI reset used to destroy.
        entry['fault'] = [r.get('result') for r in st.get('after') or [] if 'fault' in str(r.get('result'))]
    print(name, 'rc=', p.returncode, 'survived=', entry.get('survived_seconds'), flush=True)
    save()

    if a.skip_read:
        continue
    # The reboot lands on Android B; give it a short settle time before booting the loader again.
    for _ in range(30):
        try:
            r = subprocess.run(
                [ADB, '-s', SERIAL, 'shell', 'getprop sys.boot_completed'],
                capture_output=True, text=True, timeout=8)
            if '1' in (r.stdout or '').strip().splitlines():
                break
        except subprocess.TimeoutExpired:
            pass
        time.sleep(2)
    raw = vdir / 'rawdump.bin'
    cmd = [sys.executable, str(READ_PART), '--part', 'rawdump', '--offset', '0',
           '--length', '0x40000', '--out', str(raw)]
    q = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
    (vdir / 'read_part.log').write_text((q.stdout or '') + '\n=== STDERR ===\n' + (q.stderr or ''))
    entry['read_part_rc'] = q.returncode
    if raw.exists():
        data = raw.read_bytes()
        text = printable(data)
        (vdir / 'rawdump-text.log').write_text(text)
        entry['rawdump_bytes'] = len(data)
        entry['panic_text_bytes'] = len(text)
        entry['panic_markers'] = {k: text.count(k) for k in
                                  ('panic', 'Panic', 'Debugger', 'Backtrace', 'Kernel', 'rawdump')}
        entry['panic_head'] = text[:2000].splitlines()[:25]
    print(name, 'read_part rc=', q.returncode,
          'panic bytes=', entry.get('panic_text_bytes'), flush=True)
    save()

report['finished_wall'] = time.time()
save()
print('DONE', OUT, flush=True)
print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk in
                      ('survived_seconds', 'panic_text_bytes', 'panic_markers')}
                  for k, v in report['variants'].items()}, indent=2), flush=True)
